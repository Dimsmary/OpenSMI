# This file was automatically generated for projects
# without default 'CMakeLists.txt' file.

FILE(GLOB_RECURSE app_sources ${CMAKE_SOURCE_DIR}/src/*.c)
idf_component_register(SRCS ${app_sources} INCLUDE_DIRS ".")
target_compile_options(${COMPONENT_LIB} PRIVATE
    -Wno-error=format -Wno-error=format-truncation
    -Wno-error=unused-function -Wno-error=unused-variable
    -Wno-error=misleading-indentation)
