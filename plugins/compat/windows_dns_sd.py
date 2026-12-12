"""DNS-SD advertisement backed by the Windows 10+ DNS client API."""

import ctypes
import os


_DNS_REQUEST_PENDING = 9506


class _DnsServiceRegisterRequest(ctypes.Structure):
	_fields_ = [
		("Version", ctypes.c_uint32),
		("InterfaceIndex", ctypes.c_uint32),
		("pServiceInstance", ctypes.c_void_p),
		("pRegisterCompletionCallback", ctypes.c_void_p),
		("pQueryContext", ctypes.c_void_p),
		("hCredentials", ctypes.c_void_p),
		("unicastEnabled", ctypes.c_int32),
	]


class WindowsDnsSd:
	"""Register and unregister one DNS-SD service using dnsapi.dll."""

	def __init__(self):
		if os.name != "nt":
			raise OSError("Windows DNS-SD is available only on Windows 10 or later")
		self._dnsapi = ctypes.WinDLL("dnsapi.dll", use_last_error=True)
		self._dnsapi.DnsServiceConstructInstance.argtypes = [
			ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p,
			ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16,
			ctypes.c_uint16, ctypes.c_uint32,
			ctypes.POINTER(ctypes.c_wchar_p),
			ctypes.POINTER(ctypes.c_wchar_p),
		]
		self._dnsapi.DnsServiceConstructInstance.restype = ctypes.c_void_p
		self._dnsapi.DnsServiceFreeInstance.argtypes = [ctypes.c_void_p]
		self._dnsapi.DnsServiceFreeInstance.restype = None
		self._dnsapi.DnsServiceRegister.argtypes = [
			ctypes.POINTER(_DnsServiceRegisterRequest), ctypes.c_void_p]
		self._dnsapi.DnsServiceRegister.restype = ctypes.c_uint32
		self._dnsapi.DnsServiceDeRegister.argtypes = [
			ctypes.POINTER(_DnsServiceRegisterRequest), ctypes.c_void_p]
		self._dnsapi.DnsServiceDeRegister.restype = ctypes.c_uint32
		callback_factory = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
		self._callback_type = callback_factory(None, ctypes.c_uint32,
			ctypes.c_void_p, ctypes.c_void_p)

	def register(self, service_info, on_complete):
		name = service_info.getServiceName()
		service_type = service_info.getServiceType().rstrip(".")
		fqdn = f"{name}.{service_type}.local"
		attributes = service_info.getAttributes()
		keys = tuple(attributes)
		values = tuple(value.decode("utf-8") for value in attributes.values())
		key_array = (ctypes.c_wchar_p * len(keys))(*keys) if keys else None
		value_array = (ctypes.c_wchar_p * len(values))(*values) if values else None
		instance = self._dnsapi.DnsServiceConstructInstance(
			fqdn, None, None, None, service_info.getPort(), 0, 0,
			len(keys), key_array, value_array)
		if not instance:
			raise OSError(ctypes.get_last_error(), "DnsServiceConstructInstance failed")
		handle = {"instance": instance, "complete": on_complete}
		request = _DnsServiceRegisterRequest()
		request.Version = 1
		request.InterfaceIndex = 0
		request.pServiceInstance = instance
		request.pQueryContext = None
		request.hCredentials = None
		request.unicastEnabled = False

		def completed(status, _context, returned_instance):
			try:
				completion = handle.get("complete")
				if completion is not None:
					completion(int(status))
			finally:
				if returned_instance:
					self._dnsapi.DnsServiceFreeInstance(returned_instance)
				if handle.get("unregistering") and not status:
					original = handle.pop("instance", None)
					if original:
						self._dnsapi.DnsServiceFreeInstance(original)
					handle.pop("request", None)

		callback = self._callback_type(completed)
		request.pRegisterCompletionCallback = ctypes.cast(callback, ctypes.c_void_p).value
		status = self._dnsapi.DnsServiceRegister(ctypes.byref(request), None)
		if status != _DNS_REQUEST_PENDING:
			self._dnsapi.DnsServiceFreeInstance(instance)
			raise OSError(status, "DnsServiceRegister failed")
		handle.update(request=request, callback=callback)
		return handle

	def unregister(self, registration, on_complete):
		handle = registration.get("native")
		if not handle or "request" not in handle:
			raise RuntimeError("DNS-SD service is not registered")
		handle["complete"] = on_complete
		handle["unregistering"] = True
		status = self._dnsapi.DnsServiceDeRegister(
			ctypes.byref(handle["request"]), None)
		if status != _DNS_REQUEST_PENDING:
			handle.pop("unregistering", None)
			raise OSError(status, "DnsServiceDeRegister failed")
