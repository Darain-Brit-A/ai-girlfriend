import re

# end punctuation followed by space, or a newline; "3.5" has no space so it never splits
END = re.compile(r"(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bMrs)[.!?…।]+(?=\s)|\n")
MIN, MAX = 12, 200


class SentenceSplitter:
    def __init__(self):
        self.buf = ""

    def feed(self, text: str) -> list[str]:
        self.buf += text
        out, start = [], 0
        for m in END.finditer(self.buf):
            piece = self.buf[start:m.end()].strip()
            if len(piece) >= MIN:
                out.append(piece)
                start = m.end()
        self.buf = self.buf[start:]
        while len(self.buf) > MAX:
            cut = max(self.buf.rfind(",", 0, MAX), self.buf.rfind(" ", 0, MAX))
            cut = cut + 1 if cut > 0 else MAX
            out.append(self.buf[:cut].strip())
            self.buf = self.buf[cut:]
        return out

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []
