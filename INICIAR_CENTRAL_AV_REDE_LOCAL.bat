@echo off
setlocal
for %%I in ("%~dp0.") do set "RAIZ_PROJETO=%%~fI"

title Central Comercial AV - Rede local
echo.
echo ===============================================================
echo   CENTRAL COMERCIAL AV - ACESSO NA REDE LOCAL
echo ===============================================================
echo O frontend sera vinculado ao IPv4 privado desta maquina.
echo API, banco de dados e servicos auxiliares permanecem em loopback.
echo Envio real de homologacao pode ser habilitado para ate quatro contatos
echo autorizados por campanha, apos confirmacao na tela de Campanhas.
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
    echo Copie .env.windows.example para .env.windows e configure o banco local.
    echo.
    pause
    exit /b 1
)

choice /C SN /N /M "Confirma backup preservado e habilita envio individual de teste? [S/N] "
if errorlevel 2 goto INICIAR_SEM_ENVIO

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%RAIZ_PROJETO%\scripts\iniciar_central_av.ps1" -ProjectRoot "%RAIZ_PROJETO%" -FrontendPort 8512 -EnableLanAccess -EnableWhatsAppTestSend -BackupCustodyConfirmed
goto FINALIZAR_INICIALIZACAO

:INICIAR_SEM_ENVIO
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%RAIZ_PROJETO%\scripts\iniciar_central_av.ps1" -ProjectRoot "%RAIZ_PROJETO%" -FrontendPort 8512 -EnableLanAccess

:FINALIZAR_INICIALIZACAO
set "CODIGO_SAIDA=%ERRORLEVEL%"

if not "%CODIGO_SAIDA%"=="0" (
    echo.
    echo [ERRO] A Central nao foi iniciada. Leia a mensagem acima.
    echo.
    pause
)

endlocal & exit /b %CODIGO_SAIDA%
