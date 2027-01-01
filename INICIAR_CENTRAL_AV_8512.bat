@echo off
setlocal
for %%I in ("%~dp0.") do set "RAIZ_PROJETO=%%~fI"

title Central Comercial AV - Porta 8512
echo.
echo ===============================================================
echo   CENTRAL COMERCIAL AV - AMBIENTE LOCAL
echo ===============================================================
echo.

if not exist "%RAIZ_PROJETO%\.venv\Scripts\python.exe" (
    echo [ERRO] Ambiente Python nao encontrado.
    echo Execute primeiro: INSTALAR_DEPENDENCIAS_WINDOWS.bat
    echo.
    pause
    exit /b 1
)

if not exist "%RAIZ_PROJETO%\frontend\node_modules" (
    echo [ERRO] Dependencias do frontend nao encontradas.
    echo Execute primeiro: INSTALAR_DEPENDENCIAS_WINDOWS.bat
    echo.
    pause
    exit /b 1
)

if not exist "%RAIZ_PROJETO%\.env.windows" (
    echo [ERRO] Arquivo .env.windows nao encontrado.
    echo Copie .env.windows.example para .env.windows e informe o acesso local ao PostgreSQL.
    echo Nenhuma senha deve ser colocada no Git.
    echo.
    pause
    exit /b 1
)

echo O envio real de homologacao pode alcancar todos os contatos autorizados
echo da fila de imagens, em lotes de 3 a cada 2 minutos apos criar a campanha.
choice /C SN /N /M "Confirma que o backup esta preservado e recuperavel e habilita esse envio? [S/N] "
if errorlevel 2 goto INICIAR_SEM_ENVIO
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%RAIZ_PROJETO%\scripts\iniciar_central_av.ps1" -ProjectRoot "%RAIZ_PROJETO%" -FrontendPort 8512 -EnableWhatsAppTestSend -BackupCustodyConfirmed
goto FINALIZAR_INICIALIZACAO

:INICIAR_SEM_ENVIO
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%RAIZ_PROJETO%\scripts\iniciar_central_av.ps1" -ProjectRoot "%RAIZ_PROJETO%" -FrontendPort 8512

:FINALIZAR_INICIALIZACAO
set "CODIGO_SAIDA=%ERRORLEVEL%"

if not "%CODIGO_SAIDA%"=="0" (
    echo.
    echo [ERRO] A Central nao foi iniciada. Leia a mensagem exibida acima.
    echo.
    pause
)

endlocal & exit /b %CODIGO_SAIDA%
