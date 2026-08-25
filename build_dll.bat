@echo off
REM Nioh3AffixCore C++ DLL 构建脚本
REM 需要安装带 C++ 工具链的 Visual Studio 和 CMake

setlocal

set "PROJECT_DIR=%~dp0Nioh3AffixCore"
set "BUILD_DIR=%PROJECT_DIR%\build"

echo ========================================
echo Building Nioh3AffixCore.dll
echo ========================================

REM 检查 CMake 是否可用
where cmake >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: CMake not found in PATH
    echo Please install CMake and add it to PATH
    exit /b 1
)

REM 创建构建目录
if not exist "%BUILD_DIR%" mkdir "%BUILD_DIR%"

REM 配置 CMake (x64 Release)
echo.
echo Configuring CMake...
cmake -S "%PROJECT_DIR%" -B "%BUILD_DIR%" -A x64
if %errorlevel% neq 0 (
    echo ERROR: CMake configuration failed
    exit /b 1
)

REM 构建 Release
echo.
echo Building Release...
cmake --build "%BUILD_DIR%" --config Release
if %errorlevel% neq 0 (
    echo ERROR: Build failed
    exit /b 1
)

echo.
echo ========================================
echo Build successful!
echo DLL location: %~dp0bin\Release\Nioh3AffixCore.dll
echo ========================================

echo Done!
pause
