@echo off
cd /d "%~dp0"
echo.
echo  REMOVE TARGET v2 - execute como Administrador se possivel
echo.
net session >nul 2>&1
if %errorLevel% neq 0 (
  echo  [AVISO] Nao esta como Admin. Clique direito - Executar como administrador
  echo.
)
where py >nul 2>&1 && (
  py -3 "%~dp0remove_target.py" %*
) || (
  python "%~dp0remove_target.py" %*
)
echo.
pause
