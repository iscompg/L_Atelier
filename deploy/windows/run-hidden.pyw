# Runs a console command with no window and exits with its exit code, for Task Scheduler (deploy/windows/services.ps1, backups).
# pythonw has no console of its own, and CREATE_NO_WINDOW gives the command one that is never shown. "-WindowStyle Hidden" is not
# enough: Windows Terminal, as the default terminal, shows a window anyway. "conhost --headless" does not pass the exit code on.
#
#   pythonw deploy\windows\run-hidden.pyw powershell.exe -NoProfile -ExecutionPolicy Bypass -File script.ps1 ...
import subprocess
import sys

sys.exit(subprocess.call(sys.argv[1:], creationflags=subprocess.CREATE_NO_WINDOW))
