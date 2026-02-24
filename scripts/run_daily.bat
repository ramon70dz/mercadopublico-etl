@echo off
setlocal enabledelayedexpansion

REM === Carpeta del proyecto
set PROJECT_DIR=C:\Users\proye\Python\mercadopublico-etl
cd /d "%PROJECT_DIR%"

REM === Python del venv (NO dependemos de activate)
set PY=%PROJECT_DIR%\.venv\Scripts\python.exe

REM === Variables OpenSearch
set OPENSEARCH_URL=https://localhost:9200
set OPENSEARCH_INDEX=licitaciones
set OPENSEARCH_USER=admin
set OPENSEARCH_PASS=Gato#2026_Opensearch!99
set CSV_SEP=,

REM === Logs
if not exist logs mkdir logs
for /f "tokens=1-3 delims=/- " %%a in ("%date%") do (
  set DD=%%a
  set MM=%%b
  set YY=%%c
)
set LOGFILE=%PROJECT_DIR%\logs\run_daily_%YY%_%MM%_%DD%.log

echo ==============================================>> "%LOGFILE%"
echo RUN DAILY - %date% %time%>> "%LOGFILE%"
echo ==============================================>> "%LOGFILE%"

REM === (Opcional pero recomendado) ping rápido a OpenSearch
REM Si esto falla, cortamos altiro (Task Scheduler lo marca como fallido)
"%PY%" -c "import os,requests; from requests.auth import HTTPBasicAuth; url=os.environ.get('OPENSEARCH_URL'); u=os.environ.get('OPENSEARCH_USER','admin'); p=os.environ.get('OPENSEARCH_PASS'); r=requests.get(url,auth=HTTPBasicAuth(u,p),verify=False,timeout=10); r.raise_for_status(); print('OpenSearch OK')" >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo ❌ OpenSearch no responde. Revisa Docker/puerto 9200.>> "%LOGFILE%"
  exit /b 1
)

REM === Ejecutar pipeline principal (TODO a log)
"%PY%" "%PROJECT_DIR%\run_daily_pipeline.py" --estado todos >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo ❌ Pipeline falló (ver log).>> "%LOGFILE%"
  exit /b 1
)

echo ✅ Pipeline OK.>> "%LOGFILE%"
exit /b 0
