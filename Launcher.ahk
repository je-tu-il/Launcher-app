; ==============================================================================
; 🚀 Launcher App — Lanceur en arrière-plan (AutoHotkey)
; ==============================================================================
; Ce script permet de lancer le Launcher Python silencieusement en arrière-plan
; sans jamais faire clignoter ou apparaître de fenêtre d'invite de commande noire (CMD).
;
; Commande principale utilisée :
;   Run, pythonw.exe "%A_ScriptDir%\Launcher.py",, Hide
; ==============================================================================

#NoEnv
#SingleInstance Force
SetWorkingDir %A_ScriptDir%

; Vérification et lancement en arrière-plan avec pythonw.exe
ScriptPath := A_ScriptDir . "\Launcher.py"

if (!FileExist(ScriptPath)) {
    MsgBox, 16, Erreur, Le fichier Launcher.py est introuvable dans :`n%A_ScriptDir%
    ExitApp
}

; Lancement silencieux
Run, pythonw.exe "%ScriptPath%", %A_ScriptDir%, Hide, LauncherPID

if (ErrorLevel) {
    ; Si pythonw n'est pas dans le PATH standard, tentative avec le chemin complet Windows
    EnvGet, LocalAppData, LOCALAPPDATA
    PythonW_Alt := LocalAppData . "\Programs\Python\Python313\pythonw.exe"
    if (FileExist(PythonW_Alt)) {
        Run, "%PythonW_Alt%" "%ScriptPath%", %A_ScriptDir%, Hide, LauncherPID
    } else {
        MsgBox, 16, Erreur, Impossible de trouver pythonw.exe.`nVeuillez vous assurer que Python est bien installé et ajouté au PATH Windows.
    }
}

; Fin du script AHK une fois le launcher lancé en arrière-plan
ExitApp
