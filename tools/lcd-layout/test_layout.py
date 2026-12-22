"""Run with python -m unittest discover -s tools/lcd-layout (Tk display for GUI test)."""
from pathlib import Path
import runpy
import unittest
from types import SimpleNamespace
import tkinter as tk

m=runpy.run_path(str(Path(__file__).with_name("NeoOSSC_LCD.pyw")))
encode, decode, align = m["encode"], m["decode"], m["align"]


class LayoutTest(unittest.TestCase):
    def test_roundtrip(self):
        for rows in [("", ""), (" A   B", " "*15+"!"), m["BOOT"], m["SIGNATURE"], m["ORIGINAL"]]:
            code=encode(rows)
            self.assertEqual(len(code),60)
            self.assertEqual(decode(" "+code.lower()+"\n"), tuple(s.ljust(16) for s in rows))
            for i,ch in enumerate(code):
                bad=code[:i]+("A" if ch!="A" else "B")+code[i+1:]
                with self.assertRaises(ValueError):
                    decode(bad)

    def test_durations(self):
        self.assertEqual((m["BOOT_MS"], m["STATUS_MS"], m["STEP_MS"]), (500,5000,180))

    def test_scroll(self):
        for rows in [("", ""),m["FIRMWARE"], ("a"*32,"b"*32),("  test ", " hello  ")]:
            code=encode(rows,True)
            self.assertTrue(code.startswith("LCD2-"))
            self.assertEqual(decode(code),rows)
            with self.assertRaises(ValueError):
                decode(code[:-1])
        with self.assertRaises(ValueError):
            encode(("a"*33,""),True)
        self.assertEqual(m["windows"](m["FIRMWARE"],0)[1],"Nic034 / Delta I")
        self.assertEqual(m["windows"](m["FIRMWARE"],5),("AV1_RGBS 264-p","4 / Delta Island"))

        for i in range(49):
            a,b=m["windows"](m["FIRMWARE"],i)
            self.assertEqual(a,"AV1_RGBS 264-p")
            self.assertEqual(b,("Nic034 / Delta Island   "*3)[i:i+16])

    def test_reject(self):
        for text in ["é","⚠", "a\nb", "\0", " " *17,"Nic034 / Delta Island"]:
            with self.assertRaises(ValueError):
                encode(("A",text))
        self.assertTrue(all(len(v)==5 for v in m["DOTS"].values()))

    def test_align(self):
        self.assertEqual(align("  A  B  ","center"),"      A  B")
        self.assertEqual(align(" A", "right"), " "*15+"A")
        self.assertEqual(align(" A","-1"),"A")
        self.assertEqual(align("A","+1")," A")
        self.assertEqual(align(" A","left"),"A")
        self.assertEqual(align("A"*16,"+1"),"A"*16)

    def test_gui(self):
        try:
            window=tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(window.destroy)
        app=m["Editor"](window)
        window.update()
        app.load(("",""))
        x,y,dx,p=app.geo
        app.place(SimpleNamespace(x=x+15*dx+1,y=y+p*10))
        app.entries[1].insert("insert","Z")
        app.copy_btn.invoke()
        self.assertEqual(decode(window.clipboard_get()), (" "*16," "*15+"Z"))
        app.rows[0].set("12345678901234567")
        self.assertEqual(app.code.get(),"")
        self.assertEqual(app.copy_btn["state"],"disabled")
        app.load(m["SIGNATURE"])
        app.toggle()
        app.copy()
        self.assertEqual(decode(window.clipboard_get())[1],"  Delta Island  ")
        self.assertEqual(app.copy_btn["state"],"normal")
        app.load(m["FIRMWARE"],True)
        app.copy()
        self.assertEqual(decode(window.clipboard_get()),m["FIRMWARE"])
        self.assertIsNotNone(app.timer)
        token=app.code.get()
        app.toggle_menu()
        self.assertEqual(app.preview(),m["MENU"])
        self.assertIsNone(app.timer)
        app.toggle_menu()
        self.assertEqual(app.preview(),m["STATUS"])
        app.replay()
        self.assertEqual(app.preview(),m["BOOT"])
        app.toggle_menu()
        self.assertIsNone(app.timer)
        self.assertEqual(app.code.get(),token)
        app.load(m["NO_SIGNAL"], True)
        self.assertEqual(app.preview(),m["MENU"])
        self.assertIsNone(app.timer)
        app.toggle_menu()
        self.assertEqual(app.preview()[1].strip(),"NO SYNC")
        app.toggle_scroll()
        self.assertIsNone(app.timer)
        self.assertEqual(app.code.get(),"")
