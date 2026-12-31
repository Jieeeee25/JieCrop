#define AppName "JieCrop 镜像裁剪器"
#define AppVersion "1.5.1"
[Setup]
AppId={{3F949663-872B-4C9A-AE8D-16BFE8D2FD24}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Jieeeee25
DefaultDirName={localappdata}\Programs\JieCropMirror
DefaultGroupName=JieCrop 镜像裁剪器
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
OutputDir=build-tools\release
OutputBaseFilename=JieCrop-Mirror-Setup-{#AppVersion}-x64
LicenseFile=LICENSE
UninstallDisplayIcon={app}\JieMirror.exe
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "build-tools\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: unchecked

[Files]
Source: "build-tools\dist\JieMirror\JieMirror.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build-tools\dist\JieMirror\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "settings.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE-SCOPE.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "build-tools\runtime-notices\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "build-tools\DriverSetup.exe"; DestDir: "{app}\driver"; Flags: ignoreversion
Source: "vendor\vdd.zip"; DestDir: "{app}\driver"; Flags: ignoreversion
Source: "使用指南.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\JieCrop 镜像裁剪器"; Filename: "{app}\JieMirror.exe"
Name: "{group}\个性化配置"; Filename: "{app}\settings.json"
Name: "{group}\卸载 JieCrop"; Filename: "{uninstallexe}"
Name: "{autodesktop}\JieCrop 镜像裁剪器"; Filename: "{app}\JieMirror.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\JieMirror.exe"; Description: "启动 JieCrop 镜像裁剪器（请先退出旧版）"; Flags: nowait postinstall skipifsilent unchecked

[Code]
var DriverStatus: Integer;

function JsonInt(Json, Key: String): String;
var I, J: Integer;
begin
  Result := '';
  I := Pos('"' + Key + '"', Json);
  if I = 0 then Exit;
  I := I + Length(Key) + 2;
  while (I <= Length(Json)) and (Json[I] <> ':') do I := I + 1;
  I := I + 1;
  while (I <= Length(Json)) and (Json[I] = ' ') do I := I + 1;
  J := I;
  while (J <= Length(Json)) and (Json[J] >= '0') and (Json[J] <= '9') do J := J + 1;
  Result := Copy(Json, I, J-I);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Helper, Mirror, Profile, ResultFile, Width, Height: String;
  Json: AnsiString;
  Code: Integer;
  Detected: Boolean;
begin
  if CurStep <> ssPostInstall then Exit;
  if WizardSilent then begin
    Log('Silent/test installation: driver and display changes skipped.');
    Exit;
  end;
  Helper := ExpandConstant('{app}\driver\DriverSetup.exe');
  Mirror := ExpandConstant('{app}\JieMirror.exe');
  DriverStatus := -1;
  Detected := Exec(Helper, '--detect', '', SW_HIDE, ewWaitUntilTerminated, DriverStatus);
  Log('VDD detection exit='+IntToStr(DriverStatus));
  if not Detected then begin
    MsgBox('无法检查虚拟显示器驱动。窗口镜像已安装，可稍后手动配置驱动。', mbInformation, MB_OK);
    Exit;
  end;
  if DriverStatus = 10 then begin
    if MsgBox('未检测到 Virtual Display Driver。' + #13#10 +
      '如需原窗口移入虚拟副屏、后台继续刷新，需要安装随包提供的签名驱动。' + #13#10 +
      '是否安装？接下来 Windows 会要求管理员授权。', mbConfirmation, MB_YESNO) <> IDYES then begin
      Log('User declined optional driver installation.');
      Exit;
    end;
    Profile := ExpandConstant('{tmp}\JieCrop-primary.json');
    if not Exec(Mirror, '--primary-profile "'+Profile+'"', '', SW_HIDE, ewWaitUntilTerminated, Code) or
       (Code <> 0) or not LoadStringFromFile(Profile, Json) then begin
      MsgBox('无法获取主屏分辨率，已跳过驱动安装；基础镜像可用。', mbInformation, MB_OK);
      Exit;
    end;
    Width := JsonInt(String(Json), 'width'); Height := JsonInt(String(Json), 'height');
    if (Width = '') or (Height = '') then begin
      MsgBox('主屏分辨率读取失败，已跳过驱动安装。', mbInformation, MB_OK);
      Exit;
    end;
    if not ShellExec('runas', Helper, '--install '+Width+' '+Height, '', SW_SHOW, ewWaitUntilTerminated, Code) then begin
      MsgBox('未获得授权或安装无法启动。基础镜像已完成安装，可稍后安装驱动。', mbInformation, MB_OK);
      Exit;
    end;
    Log('Driver installer exit='+IntToStr(Code));
    if Code = 11 then begin
      MsgBox('驱动已安装，Windows 要求重启。请在方便时重启，然后在托盘菜单匹配副屏。', mbInformation, MB_OK);
      Exit;
    end;
    if Code <> 0 then begin
      MsgBox('驱动安装失败或存在旧配置。基础镜像可使用。详情请查看 %TEMP%\JieCrop-driver-install.log。', mbError, MB_OK);
      Exit;
    end;
  end else if DriverStatus <> 0 then begin
    MsgBox('虚拟显示器驱动检测异常，已跳过自动配置。', mbInformation, MB_OK);
    Exit;
  end;
  { Existing VDD users explicitly approve changing only the canvas mode list. }
  if DriverStatus = 0 then begin
    if not Exec(Helper, '--canvas-needed', '', SW_HIDE, ewWaitUntilTerminated, Code) then Exit;
    if Code = 10 then begin
      if MsgBox('需要为现有虚拟屏添加 8K 大画布模式。请先退出旧版裁剪器并还原原窗口；管理员授权后虚拟屏将短暂刷新。是否继续？', mbConfirmation, MB_YESNO) <> IDYES then Exit;
      if not ShellExec('runas', Helper, '--upgrade-canvas', '', SW_SHOW, ewWaitUntilTerminated, Code) or (Code <> 0) then begin
        MsgBox('大画布配置未完成，裁剪器仍已安装。详情见 %TEMP%\JieCrop-driver-install.log。',mbInformation,MB_OK);
        Exit;
      end;
    end else if Code <> 0 then begin
      MsgBox('现有虚拟显示器配置不兼容，已保留原设置。',mbInformation,MB_OK); Exit;
    end;
  end;
  ResultFile := ExpandConstant('{tmp}\JieCrop-display.json');
  if not Exec(Mirror, '--configure-display "'+ResultFile+'"', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then begin
    if LoadStringFromFile(ResultFile, Json) then Log('Display profile: '+String(Json));
    MsgBox('程序已安装，虚拟副屏未能自动完全匹配。请打开 Windows 显示设置检查副屏分辨率及缩放，或启动后在托盘点击“匹配虚拟副屏与主屏”。', mbInformation, MB_OK);
  end else begin
    if LoadStringFromFile(ResultFile, Json) then Log('Display profile: '+String(Json));
    MsgBox('虚拟副屏大画布配置完成，缩放与主屏一致。', mbInformation, MB_OK);
  end;
end;
