import io
import os
import unittest
import tempfile
import urllib.error
from email.message import Message
from unittest.mock import patch
from pathlib import Path

from android_utils import (
    OnClickListener, OnLongClickListener, R, copy_to_clipboard,
    dispatch_ui_callback, run_on_ui_thread, run_on_ui_thread_async,
)
from desktop_effects import collect_effects
from extera_utils import lifecycle


class AndroidUtilsTests(unittest.TestCase):
    def test_common_android_visual_api_shims(self):
        from android_telegram import install_modules
        install_modules()
        from android.graphics import Color, PorterDuff
        from android.graphics.drawable import GradientDrawable, RippleDrawable
        from android.os import Build
        from android.text import SpannableString, TextUtils
        from android.text.style import StrikethroughSpan
        from android.view import MotionEvent
        from android.widget import ImageView
        from androidx.core.widget import NestedScrollView
        from android_views import ScrollView

        self.assertEqual(Color.parseColor("#e0e0e0"), 0xFFE0E0E0)
        self.assertEqual(Color.BLUE, 0xFF0000FF)
        self.assertEqual(PorterDuff.Mode.SRC_IN, 5)
        shape = GradientDrawable()
        shape.setShape(GradientDrawable.RECTANGLE)
        shape.setColor(Color.WHITE)
        shape.setCornerRadius(8)
        self.assertEqual(shape.corner_radius, 8)
        self.assertIsInstance(RippleDrawable(Color.BLUE, shape), RippleDrawable)
        text = SpannableString("old new")
        span = StrikethroughSpan()
        text.setSpan(span, 0, 3, SpannableString.SPAN_EXCLUSIVE_EXCLUSIVE)
        self.assertEqual(text.getSpans(0, 3, StrikethroughSpan), [span])
        self.assertEqual(TextUtils.TruncateAt.END, "end")
        self.assertEqual(MotionEvent.ACTION_CANCEL, 3)
        self.assertEqual(Build.MANUFACTURER, "AyuGram")
        image = ImageView()
        image.setScaleType(ImageView.ScaleType.CENTER)
        self.assertEqual(image.scale_type, ImageView.ScaleType.CENTER)
        self.assertIsInstance(NestedScrollView(), ScrollView)
        image.animate().alpha(0.5).scaleX(1.25).translationY(10).setDuration(150).start()
        self.assertEqual(image.alpha, 0.5)
        self.assertEqual(image.scale_x, 1.25)
        self.assertEqual(image.translation_y, 10.0)
        image.setBackground(shape)
        self.assertEqual(image.serialize()["background"]["color"], Color.WHITE)

    def test_android_bottom_sheet_facade_renders_custom_view(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.ui.ActionBar import BottomSheet
        from android.widget import LinearLayout, TextView
        from plugin_settings import bind_plugin
        from types import SimpleNamespace

        content = LinearLayout()
        label = TextView()
        label.setText("ADB Lite")
        label.setAlpha(0.75)
        content.addView(label)
        sheet = BottomSheet(None, False)
        sheet.setCustomView(content)
        with bind_plugin(SimpleNamespace(id="adb-lite")):
            with collect_effects() as effects:
                sheet.show()
                sheet.dismiss()

        alert = next(effect for effect in effects
                     if effect["type"] == "alert_dialog")
        dismiss = next(effect for effect in effects
                       if effect["type"] == "dismiss_alert_dialog")
        self.assertEqual(alert["view"]["children"][0]["text"], "ADB Lite")
        self.assertEqual(alert["view"]["children"][0]["alpha"], 0.75)
        self.assertEqual(dismiss["dialog_id"], alert["dialog_id"])

    def test_exteragram_settings_and_premium_import_shims(self):
        from android_telegram import install_modules
        install_modules()
        from com.exteragram.messenger.plugins import PluginsConstants
        from com.exteragram.messenger.plugins.models import HeaderSetting
        from org.telegram.ui.Components.Premium import StarParticlesView

        setting = HeaderSetting("adb_lite_header")
        self.assertEqual(str(setting), "adb_lite_header")
        self.assertEqual(setting.type, PluginsConstants.Settings.TYPE_HEADER)
        with self.assertRaises(NotImplementedError):
            StarParticlesView()

    def test_android_network_service_discovery_metadata_shims(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android.net.nsd import NsdManager, NsdServiceInfo

        info = NsdServiceInfo()
        info.setServiceName("ADB-Lite-test")
        info.setServiceType("_adblite._tcp")
        info.setPort(5037)
        info.setAttribute("device", "desktop")

        self.assertEqual(NsdManager.PROTOCOL_DNS_SD, 1)
        self.assertIsNotNone(NsdManager.RegistrationListener)
        self.assertEqual(info.getServiceName(), "ADB-Lite-test")
        self.assertEqual(info.getServiceType(), "_adblite._tcp")
        self.assertEqual(info.getPort(), 5037)
        self.assertEqual(info.getAttributes(), {"device": b"desktop"})
        self.assertIsInstance(Context().getSystemService(Context.NSD_SERVICE), NsdManager)

    def test_android_nsd_manager_registers_and_unregisters_dns_sd_service(self):
        from android_telegram import NsdManager, NsdServiceInfo

        class Backend:
            def register(self, info, callback):
                self.info = info
                self.register_callback = callback
                return {"service": info}

            def unregister(self, registration, callback):
                self.registration = registration
                self.unregister_callback = callback

        class Listener:
            def __init__(self):
                self.events = []

            def onServiceRegistered(self, info):
                self.events.append(("registered", info))

            def onRegistrationFailed(self, info, error):
                self.events.append(("register-failed", info, error))

            def onServiceUnregistered(self, info):
                self.events.append(("unregistered", info))

            def onUnregistrationFailed(self, info, error):
                self.events.append(("unregister-failed", info, error))

        backend = Backend()
        manager = NsdManager(lambda: backend)
        info = NsdServiceInfo()
        info.setServiceName("ADB-Lite")
        info.setServiceType("_adblite._tcp.")
        info.setPort(5037)
        info.setAttribute("device", b"desktop")
        listener = Listener()

        manager.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener)
        backend.register_callback(0)
        self.assertEqual(listener.events, [("registered", info)])
        manager.unregisterService(listener)
        self.assertIs(backend.registration["info"], info)
        backend.unregister_callback(0)
        self.assertEqual(listener.events, [("registered", info), ("unregistered", info)])

    def test_android_nsd_manager_reports_invalid_service_info(self):
        from android_telegram import NsdManager, NsdServiceInfo

        class Listener:
            def __init__(self):
                self.failure = None

            def onRegistrationFailed(self, info, error):
                self.failure = (info, error)

        manager = NsdManager(lambda: self.fail("invalid service must not initialize backend"))
        info = NsdServiceInfo()
        listener = Listener()
        manager.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener)
        self.assertEqual(listener.failure, (info, NsdManager._FAILURE_BAD_PARAMETERS))

    def test_android_nsd_registration_is_removed_when_plugin_unloads(self):
        from android_telegram import NsdManager, NsdServiceInfo
        from extera_utils.lifecycle import begin, plugin_context, stop

        class Backend:
            def register(self, info, callback):
                self.register_callback = callback
                return {"service": info}

            def unregister(self, registration, callback):
                self.unregister_callback = callback

        class Listener:
            def __init__(self):
                self.events = []

            def onServiceRegistered(self, info):
                self.events.append("registered")

            def onServiceUnregistered(self, info):
                self.events.append("unregistered")

        backend = Backend()
        manager = NsdManager(lambda: backend)
        info = NsdServiceInfo()
        info.setServiceName("ADB-Lite")
        info.setServiceType("_adblite._tcp")
        info.setPort(5037)
        listener = Listener()
        begin("nsd_lifecycle_test")
        with plugin_context("nsd_lifecycle_test"):
            manager.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener)
        backend.register_callback(0)
        self.assertEqual(listener.events, ["registered"])

        stop("nsd_lifecycle_test")
        backend.unregister_callback(0)
        self.assertEqual(listener.events, ["registered"])

    def test_exteragram_badge_reflection_and_plugin_lifecycle_effects(self):
        from android_telegram import install_modules, _JavaLong
        from desktop_effects import collect_effects
        from extera_utils.lifecycle import begin, plugin_context, stop
        from hook_utils import find_class, java_class

        install_modules()
        controller_class = java_class(find_class(
            "com.exteragram.messenger.badges.BadgesController"))
        api_source_class = java_class(find_class(
            "com.exteragram.messenger.badges.source.ApiBadgeSource"))
        badge_info_class = java_class(find_class(
            "com.exteragram.messenger.badges.source.ApiBadgeSource$BadgeInfo"))
        badge_dto_class = java_class(find_class(
            "com.exteragram.messenger.api.dto.BadgeDTO"))
        profile_status_class = java_class(find_class(
            "com.exteragram.messenger.api.model.ProfileStatus"))
        self.assertIsNotNone(controller_class)
        controller = controller_class.getDeclaredField("INSTANCE").get(None)
        source = controller_class.getDeclaredField("apiBadgeSource").get(controller)
        cache = api_source_class.getDeclaredField("cache").get(source)
        string_class = java_class("java.lang.String")
        long_class = java_class("long")
        boolean_class = java_class("boolean")
        int_class = java_class("int")
        badge = badge_dto_class.getDeclaredConstructor(
            long_class, string_class).newInstance(8675309, "Plugin developer")
        info = badge_info_class.getDeclaredConstructor(
            badge_dto_class, profile_status_class, boolean_class,
            int_class).newInstance(badge,
                profile_status_class.target.DEVELOPER, True, 12)

        begin("badge_reflection_test")
        with plugin_context("badge_reflection_test"), collect_effects() as effects:
            cache.put(_JavaLong(424242), info)
            self.assertEqual(controller.getBadge(424242).documentId, 8675309)
            self.assertTrue(controller.isDeveloper(424242))
        self.assertEqual(effects, [{"type": "profile_badge_set",
            "plugin_id": "badge_reflection_test", "peer_id": 424242,
            "document_id": "8675309", "text": "Plugin developer",
            "status": "DEVELOPER"}])

        with collect_effects() as cleanup_effects:
            stop("badge_reflection_test")
        self.assertEqual(cleanup_effects, [{"type": "profile_badge_clear_plugin",
            "plugin_id": "badge_reflection_test"}])
        self.assertIsNone(cache.get(424242))

    def test_android_matrix_applies_fractional_scale_and_mirroring(self):
        from android_telegram import _DesktopMatrix
        from PIL import Image

        image = Image.new("RGB", (2, 1))
        image.putpixel((0, 0), (255, 0, 0))
        image.putpixel((1, 0), (0, 0, 255))
        matrix = _DesktopMatrix()
        matrix.setScale(-1.5, 2.0)
        result = matrix._apply(image, filtering=False)
        self.assertEqual(result.size, (3, 2))
        self.assertEqual(result.getpixel((0, 0)), (0, 0, 255))
        self.assertEqual(result.getpixel((2, 0)), (255, 0, 0))

    def test_http_connection_posts_body_and_reads_success_response(self):
        from android_telegram import _DesktopHttpConnection
        response = io.BytesIO(b"accepted")
        response.status = 201
        response.reason = "Created"
        response.headers = Message()
        response.headers["Content-Type"] = "application/json"
        response.headers["Content-Length"] = "8"
        response.headers["X-Count"] = "19"
        response.headers["Last-Modified"] = "Thu, 01 Jan 1970 00:00:00 GMT"
        seen = []
        def open_request(request, timeout=None):
            seen.append((request.get_method(), request.data, request.headers, timeout))
            return response
        connection = _DesktopHttpConnection("https://example.test/submit")
        connection.setRequestMethod("POST")
        connection.setDoOutput(True)
        connection.setRequestProperty("Content-Type", "application/json")
        connection.setRequestProperty("Accept", "application/json")
        connection.addRequestProperty("accept", "text/plain")
        self.assertEqual(connection.getRequestProperty("ACCEPT"),
            "application/json, text/plain")
        self.assertEqual(connection.getRequestProperties()["Accept"],
            ["application/json, text/plain"])
        connection.getOutputStream().write(b'{"ok":true}')
        with patch("android_telegram.urllib.request.urlopen", open_request):
            self.assertEqual(connection.getResponseCode(), 201)
            self.assertIsNone(connection.getErrorStream())
            self.assertEqual(connection.getInputStream().read(), b"accepted")
            self.assertEqual(connection.getContentType(), "application/json")
            self.assertEqual(connection.getContentLength(), 8)
            self.assertEqual(connection.getHeaderField("content-type"), "application/json")
            self.assertEqual(connection.getHeaderFieldKey(0), "Content-Type")
            self.assertEqual(connection.getHeaderField(0), "application/json")
            self.assertEqual(connection.getHeaderFields()["Content-Length"], ["8"])
            self.assertEqual(connection.getHeaderFieldInt("X-Count", 0), 19)
            self.assertEqual(connection.getHeaderFieldLong("missing", -1), -1)
            self.assertEqual(connection.getHeaderFieldDate("Last-Modified", -1), 0)
        self.assertEqual(seen[0][0:2], ("POST", b'{"ok":true}'))
        self.assertIn(("Content-type", "application/json"), seen[0][2].items())
        connection.disconnect()

    def test_http_connection_input_and_cache_options(self):
        from android_telegram import _DesktopHttpConnection
        connection = _DesktopHttpConnection("https://example.test")
        self.assertTrue(connection.getDoInput())
        self.assertTrue(connection.getUseCaches())
        connection.setDoInput(False)
        connection.setUseCaches(False)
        self.assertFalse(connection.getDoInput())
        self.assertFalse(connection.getUseCaches())
        with self.assertRaisesRegex(RuntimeError, "Input is disabled"):
            connection.getInputStream()

    def test_http_connection_can_disable_redirect_following_per_instance(self):
        from android_telegram import _DesktopHttpConnection
        from unittest.mock import Mock
        response = io.BytesIO(b"redirect")
        response.status = 302
        response.reason = "Found"
        response.headers = Message()
        opener = Mock()
        opener.open.return_value = response
        connection = _DesktopHttpConnection("https://example.test/start")
        self.assertTrue(connection.getInstanceFollowRedirects())
        connection.setInstanceFollowRedirects(False)
        self.assertFalse(connection.getInstanceFollowRedirects())
        with patch("android_telegram.urllib.request.build_opener",
                return_value=opener) as build_opener:
            self.assertEqual(connection.getResponseCode(), 302)
        build_opener.assert_called_once()
        opener.open.assert_called_once()
        connection.disconnect()

    def test_http_connection_default_redirect_setting_is_restored(self):
        from android_telegram import _DesktopHttpConnection
        original = _DesktopHttpConnection.getFollowRedirects()
        try:
            _DesktopHttpConnection.setFollowRedirects(False)
            self.assertFalse(_DesktopHttpConnection.getFollowRedirects())
            self.assertFalse(_DesktopHttpConnection(
                "https://example.test").getInstanceFollowRedirects())
        finally:
            _DesktopHttpConnection.setFollowRedirects(original)

    def test_http_connection_exposes_error_body_on_error_stream(self):
        from android_telegram import _DesktopHttpConnection
        error = urllib.error.HTTPError("https://example.test", 400,
            "Bad Request", {}, io.BytesIO(b"invalid"))
        connection = _DesktopHttpConnection("https://example.test")
        with patch("android_telegram.urllib.request.urlopen", side_effect=error):
            self.assertEqual(connection.getResponseCode(), 400)
            self.assertEqual(connection.getErrorStream().read(), b"invalid")
        connection.disconnect()

    def test_ui_thread_zero_delay_runs_asynchronously_on_host_dispatch(self):
        seen = []
        with collect_effects() as effects:
            handle = run_on_ui_thread(lambda: seen.append("done"))
        self.assertEqual(seen, [])
        self.assertEqual(effects[0]["type"], "schedule_ui_callback")
        self.assertEqual(effects[0]["delay_ms"], 0)
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(seen, ["done"])
        self.assertFalse(handle.cancelled)

    def test_ui_thread_delay_uses_milliseconds_and_is_cancellable(self):
        called = []
        with collect_effects() as effects:
            handle = run_on_ui_thread(lambda: called.append(True), delay=20)
            self.assertTrue(handle.cancel())
        self.assertEqual(effects[0]["delay_ms"], 20)
        self.assertEqual(effects[1], {"type": "cancel_ui_callback",
            "callback_id": effects[0]["callback_id"]})
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(called, [])

    def test_ui_thread_async_future_completes_after_host_dispatch(self):
        with collect_effects() as effects:
            future = run_on_ui_thread_async(lambda left, right: left + right, 2, 3)
        self.assertFalse(future.done())
        dispatch_ui_callback(effects[0]["callback_id"])
        self.assertEqual(future.result(), 5)

    def test_ui_thread_rejects_bad_callback_and_delay(self):
        with self.assertRaises(TypeError):
            run_on_ui_thread(None)
        with self.assertRaises(TypeError):
            run_on_ui_thread(lambda: None, delay=True)

    def test_android_utilities_run_on_ui_thread_accepts_java_runnable(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.messenger import AndroidUtilities
        from org.telegram.ui.ActionBar import Theme
        from android_utils import R
        self.assertEqual(AndroidUtilities.dp(12), 12)
        self.assertIsInstance(Theme.key_dialogBackground, str)
        self.assertEqual(Theme.getColor(Theme.key_dialogBackground), 0xFFFFFFFF)
        seen = []
        runnable = R(lambda: seen.append("ran"))
        with collect_effects() as effects:
            self.assertIsNone(AndroidUtilities.runOnUIThread(runnable, 15))
        self.assertEqual(effects[0]["type"], "schedule_ui_callback")
        self.assertEqual(effects[0]["delay_ms"], 15)
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(seen, ["ran"])

    def test_android_utilities_cancel_run_on_ui_thread_cancels_pending_runnable(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.messenger import AndroidUtilities
        from android_utils import R
        seen = []
        runnable = R(lambda: seen.append("ran"))
        with collect_effects() as effects:
            AndroidUtilities.runOnUIThread(runnable)
            self.assertIsNone(AndroidUtilities.cancelRunOnUIThread(runnable))
        self.assertEqual(effects[1]["type"], "cancel_ui_callback")
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(seen, [])
        with self.assertRaises(ValueError):
            run_on_ui_thread(lambda: None, delay=float("inf"))

    def test_android_handler_posts_and_cancels_runnable_callbacks(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Handler, Looper
        from java.lang import Runnable
        seen = []

        class Callback(Runnable):
            def run(self): seen.append("posted")

        handler = Handler(Looper.getMainLooper())
        callback = Callback()
        with collect_effects() as effects:
            self.assertTrue(handler.postDelayed(callback, 25))
        self.assertEqual(effects[0]["delay_ms"], 25)
        dispatch_ui_callback(effects[0]["callback_id"])
        self.assertEqual(seen, ["posted"])

    def test_android_handler_removes_all_pending_callbacks_on_teardown(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Handler, Looper
        from java.lang import Runnable
        seen = []

        class Callback(Runnable):
            def __init__(self, value): self.value = value
            def run(self): seen.append(self.value)

        handler = Handler(Looper.getMainLooper())
        with collect_effects() as effects:
            handler.postDelayed(Callback("one"), 10)
            handler.postDelayed(Callback("two"), 20)
            handler.removeCallbacksAndMessages(None)
        self.assertEqual(len(effects), 4)
        for effect in effects[:2]:
            dispatch_ui_callback(effect["callback_id"])
        self.assertEqual(seen, [])

    def test_java_scanner_reads_stream_and_regex_delimited_text(self):
        from android_telegram import install_modules
        install_modules()
        from java.util import Scanner
        from io import BytesIO
        scanner = Scanner(BytesIO(b'{"tag_name":"v1.9.0"}'), "UTF-8")
        self.assertIs(scanner.useDelimiter("\\A"), scanner)
        self.assertTrue(scanner.hasNext())
        self.assertEqual(scanner.next(), '{"tag_name":"v1.9.0"}')
        self.assertFalse(scanner.hasNext())
        scanner.close()

    def test_java_string_reports_utf16_length_and_character_access(self):
        from android_telegram import install_modules
        install_modules()
        from java.lang import String

        value = String("A😀")
        self.assertEqual(value.length(), 3)
        self.assertEqual(value.charAt(0), "A")
        self.assertEqual(ord(value.charAt(1)), 0xD83D)
        self.assertEqual(ord(value.charAt(2)), 0xDE00)

    def test_java_thread_runs_targets_with_copied_plugin_context(self):
        import contextvars
        from android_telegram import install_modules
        install_modules()
        from java.lang import Thread

        token = contextvars.ContextVar("plugin-thread-test")
        token.set("account-bound")
        result = []
        thread = Thread(lambda: result.append(token.get()), "plugin-worker")
        self.assertEqual(thread.getName(), "plugin-worker")
        thread.start()
        thread.join(1000)
        self.assertFalse(thread.isAlive())
        self.assertEqual(thread.getName(), "plugin-worker")
        self.assertEqual(result, ["account-bound"])

        class Worker(Thread):
            def run(self):
                result.append("subclass")

        worker = Worker()
        worker.start()
        worker.join()
        self.assertEqual(result, ["account-bound", "subclass"])
        self.assertIsNotNone(Thread.currentThread().getName())

    def test_java_system_time_identity_and_arraycopy(self):
        from android_telegram import install_modules
        install_modules()
        from java.lang import System

        before = System.currentTimeMillis()
        self.assertGreaterEqual(System.currentTimeMillis(), before)
        self.assertLessEqual(System.nanoTime(), System.nanoTime())
        value = object()
        self.assertEqual(System.identityHashCode(value),
            System.identityHashCode(value))
        self.assertEqual(System.identityHashCode(None), 0)
        values = [1, 2, 3, 4]
        System.arraycopy(values, 0, values, 1, 3)
        self.assertEqual(values, [1, 1, 2, 3])
        self.assertEqual(System.lineSeparator(), os.linesep)
        with self.assertRaises(IndexError):
            System.arraycopy(values, 0, values, 2, 3)

    def test_java_math_rounding_integer_division_and_overflow(self):
        from android_telegram import install_modules
        install_modules()
        from java.lang import Math, StrictMath

        self.assertEqual(Math.round(2.5), 3)
        self.assertEqual(Math.round(-1.5), -1)
        self.assertEqual(Math.floorDiv(-7, 3), -3)
        self.assertEqual(Math.floorMod(-7, 3), 2)
        self.assertEqual(Math.toDegrees(Math.PI), 180.0)
        self.assertEqual(Math.hypot(3, 4), 5.0)
        self.assertEqual(StrictMath.sqrt(81), 9.0)
        with self.assertRaises(ArithmeticError):
            Math.addExact((1 << 63) - 1, 1)
        with self.assertRaises(ArithmeticError):
            Math.toIntExact(1 << 31)

    def test_java_time_unit_conversions_and_long_saturation(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import TimeUnit

        self.assertEqual(TimeUnit.SECONDS.toMillis(3), 3000)
        self.assertEqual(TimeUnit.MILLISECONDS.toSeconds(-1500), -1)
        self.assertEqual(TimeUnit.SECONDS.convert(2, TimeUnit.MINUTES), 120)
        self.assertEqual(TimeUnit.NANOSECONDS.toMillis(999999), 0)
        self.assertEqual(TimeUnit.DAYS.toNanos(1 << 63), (1 << 63) - 1)
        self.assertEqual(TimeUnit.valueOf("HOURS"), TimeUnit.HOURS)
        self.assertEqual(len(TimeUnit.values()), 7)

    def test_java_executor_service_submits_with_context_and_terminates(self):
        import contextvars
        from android_telegram import _JavaExecutionException, install_modules
        install_modules()
        from java.util.concurrent import Executors, TimeUnit

        token = contextvars.ContextVar("executor-context")
        token.set("plugin-state")
        executor = Executors.newSingleThreadExecutor()
        try:
            future = executor.submit(lambda: token.get())
            self.assertEqual(future.get(1, TimeUnit.SECONDS), "plugin-state")
            self.assertTrue(future.isDone())
            failed = executor.submit(lambda: 1 / 0)
            with self.assertRaises(_JavaExecutionException) as raised:
                failed.get()
            self.assertIsInstance(raised.exception.getCause(), ZeroDivisionError)
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(1, TimeUnit.SECONDS))
        self.assertTrue(executor.isShutdown())
        self.assertTrue(executor.isTerminated())

    def test_java_atomic_values_are_thread_safe_and_compare_by_identity(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import Executors, TimeUnit
        from java.util.concurrent.atomic import AtomicBoolean, AtomicInteger, AtomicLong, AtomicReference

        counter = AtomicInteger()
        executor = Executors.newFixedThreadPool(8)
        try:
            futures = [executor.submit(lambda: [counter.incrementAndGet()
                for _ in range(500)]) for _ in range(8)]
            for future in futures:
                future.get(2, TimeUnit.SECONDS)
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))
        self.assertEqual(counter.get(), 4000)
        self.assertTrue(counter.compareAndSet(4000, 4001))
        self.assertFalse(counter.compareAndSet(4000, 0))
        self.assertEqual(AtomicInteger((1 << 31) - 1).incrementAndGet(), -(1 << 31))
        self.assertEqual(AtomicLong((1 << 63) - 1).incrementAndGet(), -(1 << 63))

        flag = AtomicBoolean()
        self.assertTrue(flag.compareAndSet(False, True))
        self.assertTrue(flag.getAndSet(False))
        first, equal_but_distinct = [], []
        reference = AtomicReference(first)
        self.assertFalse(reference.compareAndSet(equal_but_distinct, None))
        self.assertTrue(reference.compareAndSet(first, equal_but_distinct))

    def test_java_countdown_latch_supports_waiters_and_timeouts(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import CountDownLatch, Executors, TimeUnit

        latch = CountDownLatch(1)
        executor = Executors.newSingleThreadExecutor()
        try:
            waiting = executor.submit(lambda: latch.await_(1, TimeUnit.SECONDS))
            latch.countDown()
            self.assertTrue(waiting.get(2, TimeUnit.SECONDS))
            self.assertEqual(latch.getCount(), 0)
            self.assertTrue(latch.await_(0, TimeUnit.MILLISECONDS))
            self.assertFalse(CountDownLatch(1).await_(1, TimeUnit.MILLISECONDS))
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))

    def test_java_semaphore_acquire_release_and_timed_try(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import Semaphore, TimeUnit

        semaphore = Semaphore(2, True)
        self.assertEqual(semaphore.availablePermits(), 2)
        self.assertTrue(semaphore.tryAcquire(2))
        self.assertEqual(semaphore.availablePermits(), 0)
        self.assertFalse(semaphore.tryAcquire())
        self.assertFalse(semaphore.tryAcquire(1, TimeUnit.MILLISECONDS))
        semaphore.release()
        self.assertTrue(semaphore.tryAcquire(1, 1, TimeUnit.SECONDS))
        self.assertEqual(semaphore.drainPermits(), 0)

    def test_java_reentrant_lock_and_concurrent_hash_map_under_contention(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import ConcurrentHashMap, Executors, TimeUnit
        from java.util.concurrent.locks import ReentrantLock

        lock = ReentrantLock()
        lock.lock()
        lock.lock()
        self.assertTrue(lock.isLocked())
        self.assertTrue(lock.isHeldByCurrentThread())
        self.assertEqual(lock.getHoldCount(), 2)
        lock.unlock()
        self.assertEqual(lock.getHoldCount(), 1)
        lock.unlock()
        self.assertFalse(lock.isLocked())
        self.assertTrue(lock.tryLock())
        lock.unlock()

        shared = ConcurrentHashMap()
        self.assertEqual(shared.putIfAbsent("count", 0), None)
        executor = Executors.newFixedThreadPool(8)
        try:
            futures = [executor.submit(lambda: [shared.merge(
                "count", 1, lambda old, new: old + new) for _ in range(500)])
                for _ in range(8)]
            for future in futures:
                future.get(2, TimeUnit.SECONDS)
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))
        self.assertEqual(shared.get("count"), 4000)
        self.assertEqual(shared.computeIfAbsent("other", lambda key: len(key)), 5)
        self.assertEqual(shared.compute("other", lambda key, old: old + 1), 6)
        self.assertEqual(shared.size(), 2)

    def test_java_condition_wait_releases_and_restores_reentrant_lock(self):
        import threading
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import Executors, TimeUnit
        from java.util.concurrent.locks import ReentrantLock

        lock = ReentrantLock()
        condition = lock.newCondition()
        ready = threading.Event()
        executor = Executors.newSingleThreadExecutor()

        def waiter():
            lock.lock()
            lock.lock()
            ready.set()
            signaled = condition.await_(2, TimeUnit.SECONDS)
            hold_count = lock.getHoldCount()
            lock.unlock()
            lock.unlock()
            return signaled, hold_count

        try:
            future = executor.submit(waiter)
            self.assertTrue(ready.wait(1))
            lock.lock()
            try:
                condition.signalAll()
            finally:
                lock.unlock()
            self.assertEqual(future.get(3, TimeUnit.SECONDS), (True, 2))
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))
        self.assertFalse(lock.isLocked())
        with self.assertRaises(RuntimeError):
            condition.signal()

    def test_android_shared_preferences_persist_typed_values_and_notify(self):
        import tempfile
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android_telegram import ApplicationLoader, _DesktopSharedPreferences
        import file_utils

        class Listener:
            def __init__(self):
                self.changed = []

            def onSharedPreferenceChanged(self, preferences, key):
                self.changed.append(key)

        with tempfile.TemporaryDirectory() as root:
            with patch.object(file_utils, "get_plugins_dir", return_value=root):
                context = ApplicationLoader.applicationContext
                self.assertIsInstance(context, Context)
                preferences = context.getSharedPreferences("plugin-state",
                    Context.MODE_PRIVATE)
                listener = Listener()
                preferences.registerOnSharedPreferenceChangeListener(listener)
                self.assertTrue(preferences.edit()
                    .putString("name", "Ayu")
                    .putInt("count", 7)
                    .putLong("large", 2**40)
                    .putFloat("ratio", 1.25)
                    .putBoolean("enabled", True)
                    .putStringSet("tags", {"a", "b"})
                    .commit())
                self.assertEqual(preferences.getString("name", ""), "Ayu")
                self.assertEqual(preferences.getInt("count", 0), 7)
                self.assertEqual(preferences.getLong("large", 0), 2**40)
                self.assertEqual(preferences.getFloat("ratio", 0), 1.25)
                self.assertTrue(preferences.getBoolean("enabled", False))
                self.assertEqual(preferences.getStringSet("tags", set()), {"a", "b"})
                self.assertEqual(set(listener.changed), {
                    "name", "count", "large", "ratio", "enabled", "tags"})
                path = preferences._path
                reloaded = _DesktopSharedPreferences(path)
                self.assertEqual(reloaded.getAll()["tags"], {"a", "b"})
                with self.assertRaises(TypeError):
                    preferences.getBoolean("count", False)
                self.assertTrue(preferences.edit().remove("name").clear()
                    .putString("after-clear", "ok").commit())
                self.assertEqual(preferences.getAll(), {"after-clear": "ok"})

    def test_java_http_stream_read_fills_mutable_buffer(self):
        from android_telegram import _DesktopHttpInputStream
        from io import BytesIO
        stream = _DesktopHttpInputStream(BytesIO(b"abcdef"))
        buffer = bytearray(5)
        self.assertEqual(stream.read(buffer, 1, 3), 3)
        self.assertEqual(buffer, b"\x00abc\x00")
        self.assertEqual(stream.read(buffer), 3)
        self.assertEqual(buffer, b"defc\x00")
        self.assertEqual(stream.read(buffer), -1)
        stream.close()

    def test_java_file_child_and_file_output_stream_buffer_write(self):
        from android_telegram import install_modules
        install_modules()
        from java.io import File, FileInputStream, FileOutputStream
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = File(temp_dir, "cache")
            self.assertTrue(folder.mkdirs())
            self.assertTrue(folder.isDirectory())
            self.assertFalse(folder.mkdirs())
            self.assertEqual(folder.getParentFile(), File(temp_dir))
            target = File(folder, "plugin.py")
            self.assertTrue(target.createNewFile())
            self.assertFalse(target.createNewFile())
            self.assertTrue(target.isFile())
            input_stream = FileInputStream(target)
            try:
                self.assertEqual(input_stream.available(), 0)
            finally:
                input_stream.close()
            stream = FileOutputStream(target)
            try:
                self.assertEqual(stream.write(bytearray(b"_ABCD_"), 1, 4), 4)
            finally:
                stream.close()
            self.assertEqual(Path(target.getAbsolutePath()).read_bytes(), b"ABCD")
            self.assertTrue(target.exists())
            self.assertEqual(target.length(), 4)
            input_stream = FileInputStream(target)
            try:
                self.assertEqual(input_stream.available(), 4)
                input_stream.mark(4)
                self.assertEqual(input_stream.skip(2), 2)
                buffer = bytearray(2)
                self.assertEqual(input_stream.read(buffer), 2)
                self.assertEqual(buffer, b"CD")
                input_stream.reset()
                self.assertEqual(input_stream.read(), b"ABCD")
            finally:
                input_stream.close()
            with FileOutputStream(target, True) as stream:
                stream.write(b"!")
            self.assertEqual(Path(target.getAbsolutePath()).read_bytes(), b"ABCD!")
            self.assertEqual(folder.list(), ["plugin.py"])
            self.assertEqual(folder.listFiles(), [target])
            self.assertEqual(target.toURI().getScheme(), "file")
            self.assertTrue(target.toURI().toString().endswith("/cache/plugin.py"))
            self.assertTrue(target.delete())
            self.assertFalse(target.exists())
            self.assertTrue(folder.delete())
            self.assertFalse(folder.isDirectory())

    def test_listener_adapters_dispatch_expected_arguments_and_results(self):
        clicks = []
        click = OnClickListener(clicks.append)
        click.onClick("view")
        self.assertEqual(clicks, ["view"])

        self.assertTrue(OnLongClickListener(lambda _view: True).onLongClick("view"))
        self.assertFalse(OnLongClickListener(lambda _view: False).onLongClick("view"))
        self.assertTrue(OnLongClickListener(lambda _view: None).onLongClick("view"))
        self.assertTrue(OnLongClickListener(lambda _view: 1).onLongClick("view"))
        with self.assertRaises(TypeError):
            OnClickListener(None)
        with self.assertLogs("ayugram.plugin", level="INFO"):
            self.assertFalse(OnLongClickListener(
                lambda _view: (_ for _ in ()).throw(ValueError("bad")))
                .onLongClick("view"))

    def test_runnable_and_listeners_stop_with_plugin_scope(self):
        plugin_id = "listener_lifecycle_test"
        lifecycle.begin(plugin_id)
        seen = []
        with lifecycle.plugin_context(plugin_id):
            runnable = R(lambda: seen.append("run"))
            click = OnClickListener(lambda view: seen.append(view))
            long_click = OnLongClickListener(lambda _view: True)
        runnable.run()
        click.onClick("first")
        self.assertTrue(long_click.onLongClick("view"))
        lifecycle.stop(plugin_id)
        runnable.run()
        click.onClick("after-unload")
        self.assertFalse(long_click.onLongClick("view"))
        self.assertEqual(seen, ["run", "first"])

    def test_clipboard_helper_emits_copy_and_success_bulletin(self):
        with self.assertRaises(TypeError):
            copy_to_clipboard(123)
        with collect_effects() as effects:
            copy_to_clipboard("text")
        self.assertEqual(effects, [
            {"type": "clipboard", "text": "text"},
            {"type": "bulletin", "text": "Text copied to clipboard",
                "kind": "success", "duration": 2500},
        ])
        with self.assertRaisesRegex(RuntimeError, "outside a host callback"):
            copy_to_clipboard("text")


if __name__ == "__main__":
    unittest.main()
