# Keep the lib_ui migration reproducible while its submodule stays upstream.
find_package(Git REQUIRED)
get_filename_component(ayu_ui_root "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)
set(ayu_ui_patch "${ayu_ui_root}/patches/lib_ui-7.5.2.patch")
set(ayu_ui_source "${ayu_ui_root}/lib_ui")
execute_process(COMMAND "${GIT_EXECUTABLE}" apply --reverse --check "${ayu_ui_patch}"
    WORKING_DIRECTORY "${ayu_ui_source}" RESULT_VARIABLE ayu_ui_applied
    OUTPUT_QUIET ERROR_QUIET)
if (NOT ayu_ui_applied EQUAL 0)
    execute_process(COMMAND "${GIT_EXECUTABLE}" apply --check "${ayu_ui_patch}"
        WORKING_DIRECTORY "${ayu_ui_source}" RESULT_VARIABLE ayu_ui_check
        OUTPUT_QUIET ERROR_VARIABLE ayu_ui_error)
    if (NOT ayu_ui_check EQUAL 0)
        message(FATAL_ERROR "lib_ui migration cannot be applied: ${ayu_ui_error}")
    endif()
    execute_process(COMMAND "${GIT_EXECUTABLE}" apply "${ayu_ui_patch}"
        WORKING_DIRECTORY "${ayu_ui_source}" RESULT_VARIABLE ayu_ui_result)
    if (NOT ayu_ui_result EQUAL 0)
        message(FATAL_ERROR "lib_ui migration failed")
    endif()
endif()
