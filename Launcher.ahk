; ==============================================================================
; 🚀 Launcher App — Lanceur en arrière-plan (AutoHotkey)
; ==============================================================================
; Ce script permet de lancer le Launcher Python silencieusement en arrière-plan
; sans jamais faire clignoter ou apparaître de fenêtre d'invite de commande noire (CMD).
; Priorité : venv\Scripts\pythonw.exe -> pythonw.exe (PATH) -> Python AppData.
; ==============================================================================

#NoEnv
#SingleInstance Force
SetWorkingDir %A_ScriptDir%

ScriptPath := A_ScriptDir . "\Launcher.py"
VenvPythonW := A_ScriptDir . "\venv\Scripts\pythonw.exe"

if (!FileExist(ScriptPath)) {
    MsgBox, 16, Erreur, Le fichier Launcher.py est introuvable dans :`n%A_ScriptDir%
    ExitApp
}

if (FileExist(VenvPythonW)) {
    Run, "%VenvPythonW%" "%ScriptPath%", %A_ScriptDir%, Hide, LauncherPID
    ExitApp
}

Run, pythonw.exe "%ScriptPath%", %A_ScriptDir%, Hide, LauncherPID
if (ErrorLevel) {
    EnvGet, LocalAppData, LOCALAPPDATA
    FoundPython := ""
    Loop, Files, %LocalAppData%\Programs\Python\Python*\pythonw.exe
    {
        FoundPython := A_LoopFileFullPath
    }
    if (FoundPython != "" && FileExist(FoundPython)) {
        Run, "%FoundPython%" "%ScriptPath%", %A_ScriptDir%, Hide, LauncherPID
    } else {
        MsgBox, 16, Erreur, Impossible de trouver pythonw.exe.`nVeuillez vérifier que Python est installé ou lancer Lancer_Projet.bat.
    }
}

ExitApp
