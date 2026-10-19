; Morpheus Wire installer: every page in the brand's night palette (headers, welcome and finish
; pages, and the inner pages electron-builder declares), a welcome that says what is included,
; and a finish page that launches the studio.
;
; Text on the dark ground is only ever white, light gray, faded gray or light purple.

!include MUI2.nsh
!include LogicLib.nsh

!define MW_BG     "0B0E14" ; night
!define MW_FIELD  "161B26" ; inputs, list and progress wells
!define MW_TEXT   "F4F6FA" ; white: titles, choices
!define MW_SOFT   "C3C9D6" ; light gray: body copy
!define MW_FAINT  "7D869A" ; faded gray: branding line
!define MW_ACCENT "B9A6FF" ; light purple: links, progress
; The same colors as Win32 COLORREF (0x00BBGGRR) for messages that take one.
!define MW_ACCENT_REF 0xFFA6B9
!define MW_FIELD_REF  0x261B16

; Header, welcome and finish pages (installer and uninstaller).
!define MUI_BGCOLOR "${MW_BG}"
!define MUI_TEXTCOLOR "${MW_TEXT}"
!define MUI_FINISHPAGE_LINK_COLOR "${MW_ACCENT}"
; Installation details list: light gray on a dark well.
!define MUI_INSTFILESPAGE_COLORS "${MW_SOFT} ${MW_FIELD}"

!ifndef BUILD_UNINSTALLER
  !define MUI_CUSTOMFUNCTION_GUIINIT mwDarkFrame

  !define MUI_FINISHPAGE_TITLE "Morpheus Wire is ready"
  !define MUI_FINISHPAGE_TEXT "The studio is installed with its own Python engine and FFmpeg.$\r$\n$\r$\nOpen Settings, then Models, to connect a model CLI and Higgsfield. Each takes one click: Morpheus Wire installs it and opens its sign-in."
  !define MUI_FINISHPAGE_TEXT_LARGE
  !define MUI_FINISHPAGE_LINK "Morpheus Wire on GitHub"
  !define MUI_FINISHPAGE_LINK_LOCATION "https://github.com/houseepoch/Morpheus-Wire-IO"
!else
  !define MUI_CUSTOMFUNCTION_UNGUIINIT un.mwDarkFrame

  !define MUI_FINISHPAGE_TITLE "Morpheus Wire is uninstalled"
  !define MUI_FINISHPAGE_TEXT "Your projects and settings were kept. Install Morpheus Wire again any time to pick up where you left off."
!endif

; ---------------------------------------------------------------------------
; The dark pass. Modern UI colors only its own full-window pages; the inner pages keep the
; system's light dialog, and themed check boxes, radio buttons and group boxes ignore
; SetCtlColors (Modern UI un-themes them only in high-contrast mode). So each page's SHOW
; callback walks the page's controls, un-themes those that draw their own text, and colors them.

!macro MW_DARK_FUNCTIONS UN
  ; The window frame: the strip behind the buttons and the branding line.
  Function ${UN}mwDarkFrame
    Push $0
    SetCtlColors $HWNDPARENT "${MW_TEXT}" "${MW_BG}"
    GetDlgItem $0 $HWNDPARENT 1028
    SetCtlColors $0 "${MW_FAINT}" "${MW_BG}"
    GetDlgItem $0 $HWNDPARENT 1256
    SetCtlColors $0 "${MW_FAINT}" "${MW_BG}"
    Pop $0
  FunctionEnd

  ; Inner pages: every control on the page.
  Function ${UN}mwDarkPage
    Push $0
    Push $1
    Push $2
    Push $3
    FindWindow $0 "#32770" "" $HWNDPARENT
    SetCtlColors $0 "${MW_TEXT}" "${MW_BG}"
    System::Call 'user32::GetWindow(p r0, i 5) p .r1' ; GW_CHILD
    ${DoWhile} $1 P<> 0
      System::Call 'user32::GetClassNameW(p r1, w .r2, i 64) i'
      ${If} $2 == "Button"
        System::Call 'user32::GetWindowLongW(p r1, i -16) i .r3' ; GWL_STYLE
        IntOp $3 $3 & 0xF
        ; Check boxes (2,3,5,6), radio buttons (4,9) and group boxes (7); push buttons keep their theme.
        ${If} $3 >= 2
        ${AndIf} $3 <= 9
          System::Call 'UXTHEME::SetWindowTheme(p r1, w " ", w " ")'
          SetCtlColors $1 "${MW_TEXT}" "${MW_BG}"
        ${EndIf}
      ${ElseIf} $2 == "Static"
        SetCtlColors $1 "${MW_SOFT}" "${MW_BG}"
      ${ElseIf} $2 == "Edit"
        SetCtlColors $1 "${MW_TEXT}" "${MW_FIELD}"
      ${ElseIf} $2 == "msctls_progress32"
        System::Call 'UXTHEME::SetWindowTheme(p r1, w " ", w " ")'
        SendMessage $1 0x0409 0 ${MW_ACCENT_REF} ; PBM_SETBARCOLOR
        SendMessage $1 0x2001 0 ${MW_FIELD_REF}  ; PBM_SETBKCOLOR
      ${EndIf}
      System::Call 'user32::GetWindow(p r1, i 2) p .r1' ; GW_HWNDNEXT
    ${Loop}
    Pop $3
    Pop $2
    Pop $1
    Pop $0
  FunctionEnd
!macroend

!ifndef BUILD_UNINSTALLER
  !insertmacro MW_DARK_FUNCTIONS ""
!else
  !insertmacro MW_DARK_FUNCTIONS "un."
!endif

; electron-builder declares the directory, progress and finish pages itself; these wrappers keep
; Modern UI's declarations and add the dark pass as each page's SHOW callback.
!macroundef MUI_PAGE_DIRECTORY
!macro MUI_PAGE_DIRECTORY
  !ifndef MUI_PAGE_CUSTOMFUNCTION_SHOW
    !define MUI_PAGE_CUSTOMFUNCTION_SHOW mwDarkPage
  !endif
  !insertmacro MUI_PAGE_INIT
  !insertmacro MUI_PAGEDECLARATION_DIRECTORY
!macroend

!macroundef MUI_PAGE_INSTFILES
!macro MUI_PAGE_INSTFILES
  !ifndef MUI_PAGE_CUSTOMFUNCTION_SHOW
    !define MUI_PAGE_CUSTOMFUNCTION_SHOW mwDarkPage
  !endif
  !insertmacro MUI_PAGE_INIT
  !insertmacro MUI_PAGEDECLARATION_INSTFILES
!macroend

; Finish: Modern UI colors its text and link, but un-themes the Run check box only in high-contrast
; mode, so its label stays black. The page declares $mui.FinishPage.Run, so the fix follows it.
!macroundef MUI_PAGE_FINISH
!macro MUI_PAGE_FINISH
  !ifndef HIDE_RUN_AFTER_FINISH
    !ifndef MUI_PAGE_CUSTOMFUNCTION_SHOW
      !define MUI_PAGE_CUSTOMFUNCTION_SHOW mwFinishShow
    !endif
  !endif
  !insertmacro MUI_PAGE_INIT
  !insertmacro MUI_PAGEDECLARATION_FINISH
  !ifndef HIDE_RUN_AFTER_FINISH
    Function mwFinishShow
      System::Call 'UXTHEME::SetWindowTheme(p $mui.FinishPage.Run, w " ", w " ")'
      SetCtlColors $mui.FinishPage.Run "${MW_TEXT}" "${MW_BG}"
    FunctionEnd
  !endif
!macroend

!macroundef MUI_UNPAGE_INSTFILES
!macro MUI_UNPAGE_INSTFILES
  !ifndef MUI_PAGE_CUSTOMFUNCTION_SHOW
    !define MUI_PAGE_CUSTOMFUNCTION_SHOW un.mwDarkPage
  !endif
  !insertmacro MUI_UNPAGE_INIT
  !insertmacro MUI_PAGEDECLARATION_INSTFILES
!macroend

!macro customWelcomePage
  !define MUI_WELCOMEPAGE_TITLE "Welcome to Morpheus Wire"
  !define MUI_WELCOMEPAGE_TEXT "Story to screen, on your own machine: Morpheus Wire writes the story with you, designs the look, renders reference plates and Director Boards, and cuts the film.$\r$\n$\r$\nEverything the studio needs ships with it: a private Python engine with its packages, and FFmpeg. If Node.js is missing, setup adds the official LTS from nodejs.org for the agent CLIs that need it.$\r$\n$\r$\nThis is an experimental, unsigned build. If Windows SmartScreen appears, choose More info, then Run anyway.$\r$\n$\r$\nClick Next to continue."
  !insertmacro MUI_PAGE_WELCOME
  ; The install-mode page electron-builder declares next (for me / for everyone) runs this at SHOW.
  !define MUI_PAGE_CUSTOMFUNCTION_SHOW mwDarkPage
!macroend

!macro customUnWelcomePage
  !define MUI_WELCOMEPAGE_TITLE "Uninstall Morpheus Wire"
  !define MUI_WELCOMEPAGE_TEXT "This removes the Morpheus Wire studio, its bundled engine and FFmpeg.$\r$\n$\r$\nYour projects (Documents\Morpheus Projects) and your settings (.morpheuswire in your user folder) are kept.$\r$\n$\r$\nClick Next to continue."
  !insertmacro MUI_UNPAGE_WELCOME
  !define MUI_PAGE_CUSTOMFUNCTION_SHOW un.mwDarkPage
!macroend

; Agent CLIs that install through npm (Codex, Gemini, Higgsfield) need Node.js. One shared CMD
; script handles it for the wizard and for one-click CLI setup: the official LTS from nodejs.org,
; SHA-256 checked, .msi for everyone / .zip for me, and only the user PATH is edited (deduplicated).
; A failure never blocks the install: the studio runs the same script again when a CLI needs npm.
!macro customInstall
  ${If} $installMode == "all"
    StrCpy $0 "machine"
  ${Else}
    StrCpy $0 "user"
  ${EndIf}
  DetailPrint "Checking Node.js for the agent CLIs ($0)..."
  nsExec::ExecToLog '"$SYSDIR\cmd.exe" /d /s /c ""$INSTDIR\resources\deps\prepare-deps.cmd" $0"'
  Pop $1
  ${If} $1 == "0"
    DetailPrint "Node.js and the CLI folders on PATH are ready."
  ${Else}
    DetailPrint "Node.js setup did not finish (code $1); Morpheus Wire retries when a CLI needs it."
  ${EndIf}
!macroend
