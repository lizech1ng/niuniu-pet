Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = scriptDir

' 优先使用 setup.ps1 创建的虚拟环境，避免“已安装依赖但 pythonw 不在 PATH”的坑
venvPy = scriptDir & "\.venv\Scripts\pythonw.exe"
If fso.FileExists(venvPy) Then
    py = venvPy
Else
    py = "pythonw.exe"
End If

On Error Resume Next
WshShell.Run """" & py & """ """ & scriptDir & "\main.py""", 0, False
If Err.Number <> 0 Then
    MsgBox "无法启动 GogaPet（找不到可用的 Python 环境）。" & vbCrLf & vbCrLf & _
           "请在同一目录执行：" & vbCrLf & _
           "    powershell -ExecutionPolicy Bypass -File setup.ps1" & vbCrLf & vbCrLf & _
           "脚本会自动创建 .venv 并安装依赖。" & vbCrLf & _
           "或直接下载绿色免安装版 / 安装包：" & vbCrLf & _
           "    https://github.com/zhx-ic/goga-pet/releases", _
           vbExclamation, "GogaPet"
End If
On Error GoTo 0
