; Nibmark 安装脚本（Inno Setup 6）
; 编译：ISCC.exe setup.iss

#define AppName "Nibmark"
#define AppVer "1.3.0"
#define AppExe "Nibmark.exe"

[Setup]
AppId={{7A3F2B94-C1D8-4E62-8A57-3D9F16E4B082}
UsePreviousAppDir=no
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher=Nibmark
VersionInfoVersion={#AppVer}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVer}
VersionInfoDescription={#AppName} 安装程序
VersionInfoCompany=Nibmark
VersionInfoCopyright=Copyright (C) 2026 Nibmark
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=installer
OutputBaseFilename=Nibmark-Setup-{#AppVer}
SetupIconFile=app.ico
Compression=lzma2/max
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
DisableProgramGroupPage=yes
AllowNoIcons=yes
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; 许可页：GPLv3 全文（LICENSE）+ 第三方组件声明；GPLv3 要求分发二进制时同时提供源码
LicenseFile=LICENSE
InfoBeforeFile=THIRD_PARTY_NOTICES.md

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel1=欢迎安装 [name]
WelcomeLabel2=这会把 [name] {#AppVer} 安装到你的电脑。%n%n本地 Markdown 编辑器：实时预览、大纲、主题、代码高亮、公式与流程图，全部离线可用。%n%n继续请点「下一步」。
WizardSelectDir=选择安装位置
SelectDirDesc=[name] 将被安装到下面的文件夹。
SelectDirLabel3=安装程序会把 [name] 装到下面的文件夹，点「浏览」可以换一个位置。
WizardSelectTasks=选择附加任务
SelectTasksDesc=选择安装程序需要额外完成的事情。
WizardReady=准备安装
ReadyLabel1=安装程序已经准备好，可以开始安装 [name]。
ReadyLabel2a=点「安装」开始安装；想再改设置就点「上一步」。
WizardInstalling=正在安装
FinishedHeadingLabel=[name] 安装完成
FinishedLabel=点「完成」结束安装。之后可以从开始菜单或桌面启动 [name]。
ButtonNext=下一步
ButtonBack=上一步
ButtonInstall=安装
ButtonFinish=完成
ButtonCancel=取消
ButtonBrowse=浏览...

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："
Name: "associate"; Description: "关联 .md 文件（双击 Markdown 文件用本程序打开）"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
Source: "dist\Nibmark\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; IconIndex: 0
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; IconIndex: 0; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Classes\Nibmark.md"; ValueType: string; ValueName: ""; ValueData: "Markdown 文档"; Flags: uninsdeletekey; Tasks: associate
Root: HKCU; Subkey: "Software\Classes\Nibmark.md\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"; Flags: uninsdeletekey; Tasks: associate
Root: HKCU; Subkey: "Software\Classes\Nibmark.md\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Flags: uninsdeletekey; Tasks: associate
Root: HKCU; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: string; ValueName: "Nibmark.md"; ValueData: ""; Flags: uninsdeletevalue; Tasks: associate

[Run]
Filename: "{app}\{#AppExe}"; Description: "立即启动 {#AppName}"; Flags: nowait postinstall skipifsilent

; 不设置 UninstallDelete：{app}\themes 里只放用户自己的主题，卸载时保留
