@echo off
setlocal enabledelayedexpansion
for /f "tokens=* USEBACKQ" %%p in (`"%programfiles(x86)%\Microsoft Visual Studio\Installer\vswhere" -latest -property installationPath`) do call "%%p\Common7\Tools\vsDevCmd.bat" -arch=x64 -host_arch=x64
set "PATH=%PATH%;C:\Program Files (x86)\NSIS;C:\Program Files\NSIS;C:\Program Files\Git\usr\bin;C:\Program Files\Git\bin"
call buildwin\win_deps_x64.bat wx33
if errorlevel 1 exit /b 1
call cache\wx-config.bat
set "PATH=%PATH%;C:\Program Files\Poedit\GettextTools\bin;C:\Program Files (x86)\Poedit\GettextTools\bin;%wxWidgets_LIB_DIR%;%cd%\cache\buildwin"
set "ZLIB_DIR=%cd%\cache\vcpkg\installed\x64-windows"
if not exist "%ZLIB_DIR%\lib\libz.lib" exit /b 1
copy /y "%ZLIB_DIR%\lib\libz.lib" cache\buildwin\z.lib
if errorlevel 1 exit /b 1
copy /y "%ZLIB_DIR%\bin\*.dll" cache\buildwin\
if errorlevel 1 exit /b 1
cmake -S . -B build -A x64 -G "Visual Studio 18 2026" ^
 -DCMAKE_BUILD_TYPE=Release ^
 -DwxWidgets_LIB_DIR="%wxWidgets_LIB_DIR%" ^
 -DwxWidgets_ROOT_DIR="%wxWidgets_ROOT_DIR%" ^
 -DwxWidgets_CONFIGURATION=mswu ^
 -DOCPN_TARGET_TUPLE=msvc-64;10;x86_64 ^
 -DOCPN_CI_BUILD=ON -DOCPN_BUNDLE_WXDLLS=ON -DOCPN_RELEASE=0 ^
 -DCMAKE_INSTALL_PREFIX="%cd%/build/test/Release" -DOCPN_BUILD_TEST=ON ^
 -DZLIB_LIBRARY="%ZLIB_DIR%/lib/libz.lib" -DZLIB_INCLUDE_DIR="%ZLIB_DIR%/include"
if errorlevel 1 exit /b 1
cmake --build build --config Release --target ALL_BUILD -- /m:2
if errorlevel 1 exit /b 1
