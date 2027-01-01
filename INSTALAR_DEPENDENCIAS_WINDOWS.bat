@echo off
setlocal
for %%I in ("%~dp0.") do set "RAIZ_PROJETO=%%~fI"

title Central Comercial AV - Instalacao de Dependencias
echo.
echo ===============================================================
echo   CENTRAL COMERCIAL AV - INSTALACAO PARA WINDOWS
echo ===============================================================
echo.
echo Este processo instala Python, Node.js, dependencias do projeto e Ollama.
echo PostgreSQL precisa ser configurado separadamente com uma conta local do projeto.
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%RAIZ_PROJETO%\scripts\instalar_dependencias_windows.ps1" -ProjectRoot "%RAIZ_PROJETO%"
set "CODIGO_SAIDA=%ERRORLEVEL%"

if not "%CODIGO_SAIDA%"=="0" (
    echo.
    echo A instalacao terminou com pendencias. Leia as mensagens acima antes de iniciar o projeto.
) else (
    echo.
    echo Instalacao concluida.
)

echo.
pause
endlocal & exit /b %CODIGO_SAIDA%
