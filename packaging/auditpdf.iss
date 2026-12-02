; SPDX-License-Identifier: AGPL-3.0-or-later
; Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Município | Prefeitura da Cidade do Rio de Janeiro
;
; This program is free software: you can redistribute it and/or modify
; it under the terms of the GNU Affero General Public License as published by
; the Free Software Foundation, either version 3 of the License, or
; (at your option) any later version.
;
; This program is distributed in the hope that it will be useful,
; but WITHOUT ANY WARRANTY; without even the implied warranty of
; MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
; GNU Affero General Public License for more details.
;
; You should have received a copy of the GNU Affero General Public License
; along with this program.  If not, see <https://www.gnu.org/licenses/>.

; =============================================================================
; Instalador Windows Oficial — AuditPDF (CGM-Rio)
; Compilador: Inno Setup 6.1+ (ISCC.exe)
;
; Modos suportados via linha de comando (/D):
;   1) Instalador Online Leve (arquivo único ~200 MB com download opcional de VLM):
;        ISCC.exe /DBuildMode=online packaging\auditpdf.iss
;   2) Instalador Offline Completo (DiskSpanning com modelo VLM embutido):
;        ISCC.exe /DBuildMode=offline /DModelLabel=NuExtract3 /DModelStageDir=..\build\model_stage_NuExtract3 packaging\auditpdf.iss
; =============================================================================

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#ifndef BuildMode
  #define BuildMode "online"
#endif

#ifndef ModelLabel
  #define ModelLabel "NuExtract3"
#endif

#ifndef DistDir
  #define DistDir "..\dist\AuditPDF"
#endif

#ifndef OutDir
  #define OutDir "..\dist\installer"
#endif

[Setup]
AppId={{8D6A2E71-9F4C-4B2E-A13D-7C9E1B42F501}
AppName=AuditPDF
AppVersion={#AppVersion}
AppVerName=AuditPDF v{#AppVersion}
AppPublisher=Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)
AppPublisherURL=https://github.com/ADG-AUDISIS/AuditPDF
AppSupportURL=https://github.com/ADG-AUDISIS/AuditPDF/issues
DefaultDirName={autopf}\AuditPDF
DefaultGroupName=AuditPDF (CGM-Rio)
AllowNoIcons=yes
LicenseFile=..\LICENSE
SetupIconFile=..\resources\branding\auditpdf.ico
UninstallDisplayIcon={app}\AuditPDF.exe
UninstallDisplayName=AuditPDF v{#AppVersion} (CGM-Rio)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/normal
SolidCompression=no
WizardStyle=modern
CloseApplications=yes
OutputDir={#OutDir}
#if BuildMode == "offline"
OutputBaseFilename=AuditPDF-Setup-{#AppVersion}-Offline-{#ModelLabel}
DiskSpanning=yes
DiskSliceSize=1800000000
SlicesPerDisk=1
#else
OutputBaseFilename=AuditPDF-Setup-{#AppVersion}-Online
DiskSpanning=no
#endif

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos adicionais:"; Flags: checkedonce

[Dirs]
Name: "{app}\models"

[Files]
; Binários e runtime completos gerados pelo PyInstaller (inclui Tesseract 5 + por/eng/osd + llama-cpp Vulkan)
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Textos legais acessíveis diretamente na raiz da instalação (AGPL-3.0-or-later)
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
; Guia da pasta models/
Source: "..\models\README.md"; DestDir: "{app}\models"; Flags: ignoreversion
#if BuildMode == "offline"
; Modelo VLM GGUF + projetor multimodal mmproj embutidos (100% offline)
Source: "{#ModelStageDir}\*.gguf"; DestDir: "{app}\models"; Flags: ignoreversion nocompression
#endif

[Icons]
Name: "{group}\AuditPDF"; Filename: "{app}\AuditPDF.exe"; IconFilename: "{app}\AuditPDF.exe"
Name: "{group}\Pasta de Modelos VLM (models)"; Filename: "{app}\models"
Name: "{group}\Desinstalar AuditPDF"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AuditPDF"; Filename: "{app}\AuditPDF.exe"; IconFilename: "{app}\AuditPDF.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AuditPDF.exe"; Description: "Iniciar o AuditPDF agora"; Flags: nowait postinstall skipifsilent

#if BuildMode == "online"
[Code]
var
  ModelSelectPage: TInputOptionWizardPage;
  DownloadPage: TDownloadWizardPage;
  WantNuExtract3: Boolean;
  WantQwen3VL: Boolean;
  DownloadSucceeded: Boolean;

const
  URL_NUEXTRACT_BASE   = 'https://huggingface.co/numind/NuExtract3-GGUF/resolve/main/NuExtract3-Q5_K_M.gguf';
  URL_NUEXTRACT_MMPROJ = 'https://huggingface.co/numind/NuExtract3-GGUF/resolve/main/mmproj-NuExtract3-BF16.gguf';
  URL_QWEN_BASE        = 'https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF/resolve/main/Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf';
  URL_QWEN_MMPROJ      = 'https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF/resolve/main/mmproj-BF16.gguf';

  FILE_NUEXTRACT_BASE   = 'NuExtract3-Q5_K_M.gguf';
  FILE_NUEXTRACT_MMPROJ = 'NuExtract3-Q5_K_M-mmproj-BF16.gguf';
  FILE_QWEN_BASE        = 'Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf';
  FILE_QWEN_MMPROJ      = 'Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-BF16.gguf';

  SHA256_NUEXTRACT_BASE   = '1e6792f3402347785eb54e965255329e96204233b4bbf717c67a99f267736383';
  SHA256_NUEXTRACT_MMPROJ = '9a506ce43544691f4f56f1533768f43e1887ef69b8cd74b2e7a46c4d9a155a01';
  SHA256_QWEN_BASE        = '2512dbc59dfdabfee5e2652d735a7ac54ef65827f6e3211baa4bdfd922e0193b';
  SHA256_QWEN_MMPROJ      = '2a8b818a3b1bfcaa35b736ffd588da1d0c614088651548038a0423f6533fd149';

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  if Progress = ProgressMax then
    Log(Format('Download concluído com sucesso: %s', [FileName]));
  Result := True;
end;

procedure InitializeWizard;
begin
  ModelSelectPage := CreateInputOptionPage(
    wpSelectTasks,
    'Modelos de IA Local (VLM Offline — Opcional)',
    'Escolha se deseja baixar automaticamente os modelos de Visão e Linguagem durante a instalação.',
    'O AuditPDF já inclui o Tesseract OCR 5 (Português/Inglês) e o AuditNER & LGPD prontos para uso.' + #13#10 +
    'Para ativar o Modo Híbrido (manuscritos/carimbos) e a Transcrição com IA 100% offline, selecione um modelo abaixo (requer conexão com a internet durante a instalação e ~5 GB de RAM livre para execução):',
    False,
    False
  );
  ModelSelectPage.Add('NuExtract3 Q5_K_M + Visão (Recomendado — ~3,6 GB)');
  ModelSelectPage.Add('Qwen3-VL-4B Q5_K_M + Visão (Alternativo — ~3,5 GB)');
  ModelSelectPage.Values[0] := False;
  ModelSelectPage.Values[1] := False;

  DownloadPage := CreateDownloadPage(
    'Baixando Modelos de IA Local',
    'Aguarde enquanto os arquivos GGUF selecionados são baixados do Hugging Face e configurados na pasta models/.',
    @OnDownloadProgress
  );
  DownloadSucceeded := False;
end;

procedure MoveOrCopyModelFile(const SrcName, DstName: String);
var
  SrcPath, DstPath: String;
begin
  SrcPath := ExpandConstant('{tmp}\') + SrcName;
  DstPath := ExpandConstant('{app}\models\') + DstName;
  if not FileExists(SrcPath) then
    Exit;
  ForceDirectories(ExpandConstant('{app}\models'));
  if FileExists(DstPath) then
    DeleteFile(DstPath);
  if not RenameFile(SrcPath, DstPath) then
  begin
    if FileCopy(SrcPath, DstPath, False) then
      DeleteFile(SrcPath)
    else
      Log(Format('Falha ao mover modelo %s para %s', [SrcPath, DstPath]));
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  ModelsDir: String;
  NeedAny: Boolean;
begin
  Result := True;
  if CurPageID = wpReady then
  begin
    WantNuExtract3 := ModelSelectPage.Values[0];
    WantQwen3VL := ModelSelectPage.Values[1];
    DownloadSucceeded := False;

    if not WantNuExtract3 and not WantQwen3VL then
      Exit;

    ModelsDir := ExpandConstant('{app}\models\');
    DownloadPage.Clear;
    NeedAny := False;

    if WantNuExtract3 then
    begin
      if not FileExists(ModelsDir + FILE_NUEXTRACT_BASE) then
      begin
        DownloadPage.Add(URL_NUEXTRACT_BASE, FILE_NUEXTRACT_BASE, SHA256_NUEXTRACT_BASE);
        NeedAny := True;
      end;
      if not FileExists(ModelsDir + FILE_NUEXTRACT_MMPROJ) then
      begin
        DownloadPage.Add(URL_NUEXTRACT_MMPROJ, FILE_NUEXTRACT_MMPROJ, SHA256_NUEXTRACT_MMPROJ);
        NeedAny := True;
      end;
    end;

    if WantQwen3VL then
    begin
      if not FileExists(ModelsDir + FILE_QWEN_BASE) then
      begin
        DownloadPage.Add(URL_QWEN_BASE, FILE_QWEN_BASE, SHA256_QWEN_BASE);
        NeedAny := True;
      end;
      if not FileExists(ModelsDir + FILE_QWEN_MMPROJ) then
      begin
        DownloadPage.Add(URL_QWEN_MMPROJ, FILE_QWEN_MMPROJ, SHA256_QWEN_MMPROJ);
        NeedAny := True;
      end;
    end;

    if not NeedAny then
    begin
      DownloadSucceeded := True;
      Exit;
    end;

    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
        DownloadSucceeded := True;
      except
        if DownloadPage.AbortedByUser then
        begin
          Log('Download de modelos VLM cancelado pelo usuário.');
          MsgBox(
            'O download dos modelos VLM foi cancelado. A instalação do AuditPDF continuará normalmente no Modo Rápido (Tesseract OCR 5 + AuditNER). Você poderá adicionar arquivos .gguf depois na pasta models/.',
            mbInformation,
            MB_OK
          );
        end
        else
        begin
          SuppressibleMsgBox(
            'Não foi possível baixar os modelos VLM no momento:' + #13#10 +
            AddPeriod(GetExceptionMessage) + #13#10 + #13#10 +
            'O AuditPDF será instalado normalmente no Modo Rápido (Tesseract OCR 5 + AuditNER). Você poderá baixar ou copiar os arquivos .gguf depois na pasta models/.',
            mbError,
            MB_OK,
            IDOK
          );
        end;
        DownloadSucceeded := False;
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and DownloadSucceeded then
  begin
    if WantNuExtract3 then
    begin
      MoveOrCopyModelFile(FILE_NUEXTRACT_BASE, FILE_NUEXTRACT_BASE);
      MoveOrCopyModelFile(FILE_NUEXTRACT_MMPROJ, FILE_NUEXTRACT_MMPROJ);
    end;
    if WantQwen3VL then
    begin
      MoveOrCopyModelFile(FILE_QWEN_BASE, FILE_QWEN_BASE);
      MoveOrCopyModelFile(FILE_QWEN_MMPROJ, FILE_QWEN_MMPROJ);
    end;
  end;
end;
#endif
