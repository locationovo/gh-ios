package iostreams

import (
	"os"
	"sync"
)

// cursorFilter strips only EL (\x1b[K) and ED (\x1b[J), which trigger
// IGHostVT's broken full-screen redraw. SGR, cursor movement (CUU/CHA/CUP),
// carriage return, and plain bytes pass through so survey menus work.
//
// Set GH_IOS_NO_CURSOR_FILTER to bypass.
type cursorFilter struct {
	w   fileWriter
	mu  sync.Mutex
	buf []byte
}

func newCursorFilter(w fileWriter) fileWriter {
	if os.Getenv("GH_IOS_NO_CURSOR_FILTER") != "" {
		return w
	}
	return &cursorFilter{w: w}
}

func (f *cursorFilter) Fd() uintptr {
	return f.w.Fd()
}

func (f *cursorFilter) Write(p []byte) (int, error) {
	f.mu.Lock()
	defer f.mu.Unlock()

	data := p
	if len(f.buf) > 0 {
		data = append(f.buf, p...)
		f.buf = nil
	}

	out := make([]byte, 0, len(data))
	i := 0
	for i < len(data) {
		if data[i] != 0x1b {
			out = append(out, data[i])
			i++
			continue
		}
		if i+1 >= len(data) {
			f.buf = append(f.buf, data[i:]...)
			break
		}
		if data[i+1] != 0x5b {
			out = append(out, data[i], data[i+1])
			i += 2
			continue
		}
		j := i + 2
		for j < len(data) {
			c := data[j]
			if (c >= 0x30 && c <= 0x3f) || (c >= 0x20 && c <= 0x2f) {
				j++
				continue
			}
			break
		}
		if j >= len(data) {
			f.buf = append(f.buf, data[i:]...)
			break
		}
		final := data[j]
		seq := data[i : j+1]
		i = j + 1

		if final != 0x4b && final != 0x4a {
			out = append(out, seq...)
		}
	}

	if len(out) > 0 {
		if _, err := f.w.Write(out); err != nil {
			return 0, err
		}
	}
	return len(p), nil
}
