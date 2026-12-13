# Pixel-only Windows OCR worker. The parent supplies a bounded temporary file,
# never a URL, article context, credentials or a command from the document.
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$taskAdapter = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Length -eq 1 -and
    $_.GetParameters().Length -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-VisionTask($operation, $resultType) {
    $task = $taskAdapter.MakeGenericMethod($resultType).Invoke($null, @($operation))
    return $task.GetAwaiter().GetResult()
}
$language = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages |
    Where-Object { $_.LanguageTag -like "en-*" } | Select-Object -First 1
if (-not $language) { throw 'English OCR unavailable' }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if (-not $engine) { throw 'OCR initialization failed' }
$file = Wait-VisionTask ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:KB_IMAGE_PATH)) ([Windows.Storage.StorageFile])
$stream = Wait-VisionTask ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
    $decoder = Wait-VisionTask ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $maximum = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
    if ($decoder.PixelWidth -gt $maximum -or $decoder.PixelHeight -gt $maximum -or
        ([long]$decoder.PixelWidth * $decoder.PixelHeight) -gt 12000000) { throw 'Unsupported image dimensions' }
    $bitmap = Wait-VisionTask ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
        [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Wait-VisionTask ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $rows = foreach ($line in $result.Lines) {
        $word = $line.Words | Select-Object -First 1
        $box = $word.BoundingRect
        @{ text = $line.Text; x = [int]$box.X; y = [int]$box.Y }
    }
    @{ language = $language.LanguageTag; width = $decoder.PixelWidth; height = $decoder.PixelHeight; lines = @($rows) } |
        ConvertTo-Json -Compress -Depth 5
} finally {
    if ($bitmap) { $bitmap.Dispose() }
    $stream.Dispose()
}
