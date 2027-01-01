"""The three that read the picture of a page, so that each may be checked by the others: see `vote.py`.

- Tesseract, always: the only one that says where each line lies, and what it reads is what is written in the copy, unless the others agree against it.
- The OCR of Windows, where there is one: words and their places. It comes with the system, and reads in the languages that this has.
- The model of the pictures, of Ollama or of a service that is paid, when the user asks for it: only a text. It is the best at reading and the only one that may invent, as one that
  completes what it does not see; so it never decides alone.
"""

import base64
import io
import json
import logging
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional, Sequence

from PIL import Image

from app.services.llm_provider import Model, read_picture
from app.services.ocr import tesseract
from app.services.ocr.tesseract import Seen

log = logging.getLogger(__name__)
WINDOWS_SECONDS = 60  # a page takes less than one
MODEL_WIDTH = 1120  # points: with more, a model of 8B takes longer and reads no better
busy = threading.Event()  # while a model of this computer reads pages, `ai_queue` waits: the graphics card seldom has room for two
LONGEST = 4000  # tokens in a page: one that goes on is repeating itself
PROMPT = (
    "Transcribe all the text of this book page exactly as printed, including the header, the page number and the notes at its foot, keeping the line breaks. "
    "Do not correct or modernise anything. Answer only with the text."
)

# It reads one picture for each line that comes, in base64, and answers with a line of JSON. PowerShell 5.1 is in every Windows, and sees its OCR with nothing installed.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Foundation, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-For($operation, $type) { $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation)); $task.Wait(); $task.Result }
$engine = $null
foreach ($language in [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages) {
  if ($language.LanguageTag.Substring(0, 2) -eq 'LANGUAGE') { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language); break }
}
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $engine) { [Console]::Out.WriteLine('none'); exit }
[Console]::Out.WriteLine('ready')
while ($line = [Console]::In.ReadLine()) {
  $bytes = [Convert]::FromBase64String($line)
  $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
  $writer = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForWrite($stream)
  $writer.Write($bytes, 0, $bytes.Length); $writer.Flush(); $stream.Seek(0)
  $decoder = Wait-For ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Wait-For ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $result = Wait-For ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $n = 0
  $words = @(foreach ($l in $result.Lines) { foreach ($w in $l.Words) { , @($w.Text, $w.BoundingRect.X, $w.BoundingRect.Y, $w.BoundingRect.Width, $w.BoundingRect.Height, $n) }; $n++ })
  [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject $words))
  $bitmap.Dispose(); $stream.Dispose()
}
"""


class Windows:
    """The OCR of Windows, in one PowerShell that stays open while there are pages. `read` gives None when it is not there or stopped answering."""

    def __init__(self, language: str = ""):
        self.language = language.lower() or "??"
        self._lock = threading.Lock()  # one page at a time
        self._child: Optional[subprocess.Popen] = None
        self._gone = sys.platform != "win32"

    def _say(self, line: str) -> str:
        """Sends a line, if there is one, and gives the next that comes; empty when it ended or took too long."""
        child = self._child
        late = threading.Timer(WINDOWS_SECONDS, child.kill)
        late.start()
        try:
            if line:
                child.stdin.write(line.encode() + b"\n")
                child.stdin.flush()
            return child.stdout.readline().decode("utf-8", "replace").strip()
        except OSError:
            return ""
        finally:
            late.cancel()

    def _open(self) -> bool:
        if self._child is None and not self._gone:
            script = base64.b64encode(SCRIPT.replace("LANGUAGE", self.language).encode("utf-16-le")).decode()
            try:
                self._child = subprocess.Popen(
                    ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
                )
                self._gone = self._say("") != "ready"
            except OSError:
                self._gone = True
        return not self._gone

    def is_there(self) -> bool:
        with self._lock:
            return self._open()

    def read(self, picture: bytes) -> Optional[List[Seen]]:
        with self._lock:
            if not self._open():
                return None
            answer = self._say(base64.b64encode(picture).decode())
            try:
                return [Seen(t, 100, x, y, x + w, y + h, str(n)) for t, x, y, w, h, n in json.loads(answer)]
            except ValueError:  # it ended: the pages that follow go without it, and the copy says how many were read by whom
                log.warning("the OCR of Windows stopped answering")
                self._gone = True
                return None

    def close(self) -> None:
        self._gone, child = True, self._child
        if child and child.poll() is None:
            child.kill()


def for_model(picture: bytes) -> bytes:
    """The page in the size in which the model reads it. One that is wider than high has two pages of the book, and keeps twice the points."""
    image = Image.open(io.BytesIO(picture))
    width = min(image.width, MODEL_WIDTH * (2 if image.width > image.height else 1))
    out = io.BytesIO()
    image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS).save(out, "PNG", compress_level=1)
    return out.getvalue()


def ask_model(cfg: Dict[str, str], model: Model, picture: bytes) -> str:
    """The text of a page, or nothing when the model lost itself in it, as in a picture with no text."""
    return read_picture(cfg, model, PROMPT, for_model(picture), LONGEST)


def kept(lines: Sequence[tesseract.Line]) -> List[Any]:
    """As it goes in JSON."""
    return [[*line[:5], [[w.text, w.sure, w.x0, w.y0, w.x1, w.y1] for w in line.words]] for line in lines]


def taken(lines: Sequence[Any]) -> List[tesseract.Line]:
    return [tesseract.Line(tuple(box), slope, offset, size, angle, [Seen(*w, str(n)) for w in words]) for n, (box, slope, offset, size, angle, words) in enumerate(lines)]
