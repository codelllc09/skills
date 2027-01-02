"""Check launcher behavior without downloading packages or starting a browser."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "visualize" / "scripts"))
import run


class Launcher(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.venv = self.root / ".venv"
        self.python = self.venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.python.parent.mkdir(parents=True)
        self.python.touch()

    def test_commands(self):
        cases = [
            (["png", "a page.html", "out.png", "3"], [str(run.EXPORT_PNG), "a page.html", "out.png", "3"]),
            (["png","a.html","out.png","2","--page","--width","360","--dark"],
             [str(run.EXPORT_PNG),"a.html","out.png","2","--page","--width","360","--dark"]),
            (["check", "a page.html"], [str(run.CHECK_PAGE), "a page.html"]),
            (["check", "--offline", "a.html"], [str(run.CHECK_PAGE), "a.html", "--offline"]),
            (["check","a.html","--one-page"], [str(run.CHECK_PAGE),"a.html","--one-page"]),
            (["check","a.html","--png"], [str(run.CHECK_PAGE),"a.html","--png"]),
            (["check", "a.html", "--test", "()=>true"], [str(run.CHECK_PAGE),"a.html","--test","()=>true"]),
            (["setup"], None),
        ]
        for args, child in cases:
            with self.subTest(args=args), patch.object(run, "ROOT", self.root), \
                    patch.object(sys, "argv", ["run.py", "--offline", *args]), \
                    patch.dict(os.environ, UV_PROJECT_ENVIRONMENT="other", PYTHONPATH="external"), \
                    patch("run.shutil.which", return_value="uv"), patch("run.subprocess.run") as call:
                call.return_value.returncode = 0
                self.assertEqual(run.main(), 0)
                sync = call.call_args_list[0]
                cmd = sync.args[0]
                self.assertEqual([cmd[i + 1] for i, a in enumerate(cmd) if a == "--extra"], ["png"])
                self.assertTrue({"--offline", "--frozen", "--inexact", "--no-build"} <= set(cmd))
                self.assertNotIn("--no-cache", cmd)
                self.assertEqual(sync.kwargs["env"]["UV_PROJECT_ENVIRONMENT"], str(self.venv))
                self.assertNotIn("PYTHONPATH", sync.kwargs["env"])
                self.assertEqual(call.call_count, 2 if child else 1)
                if child:
                    self.assertEqual(call.call_args.args[0], [str(self.python), *child])

    def test_csv_views(self):
        import render
        f = self.root / "rows.csv"
        f.write_text("when,v,skip\n2025-02-02,0,PRIVATE\n2025-01-31,,PRIVATE\n", encoding="utf-8")
        source = render.csv_view(f, ["when", "v"], "</script>", True, "en")
        self.assertNotIn("PRIVATE", source)
        self.assertEqual(source.count("</script>"), 1)
        self.assertIn("[null,0.0]", source)
        self.assertIn("Viz.linked", source)
        for body in ["", "1,8\n1,1", "1,1\n2,NaN", "1,1\n2,offline", "2025-02-30,1\n2025-03-05,3"]:
            f.write_text("x,y\n" + body, encoding="utf-8")
            with self.assertRaises(ValueError):
                render.csv_view(f, None, "t", True, "en")
        f.write_text("tag,data\nA,</script><i>\n", encoding="utf-8")
        out = self.root / "lookup.html"
        with patch.object(sys, "argv", ["render.py", str(out), "--lookup", str(f)]):
            self.assertEqual(render.main(), 0)
        source = out.with_suffix(".fragment.html").read_text(encoding="utf-8")
        self.assertNotIn("<i>", source)
        self.assertIn("search:true", source)

    def test_explicit_csv_reductions(self):
        import render, json
        path=self.root/"batch.csv"
        path.write_text("date,key,value,keep,team\n1,F,2,Y,first\n1,F,4,Y,first\n2,F,,Y,first\n"
                        "2,M,0,Y,first\n2,M,WRONG,N,first\n2,T,PRIVATE,Y,second\n")
        def read(agg,**kwargs):
            src=render.csv_view(path,None,"Example",False,"en",matrix=True,long_fields=["date","key","value"],
                                where=[["keep","Y"],["team","first"]],agg=agg,**kwargs)
            self.assertNotIn("PRIVATE",src)
            self.assertNotIn("WRONG",src)
            spec=json.loads(json.loads(src.split("JSON.parse(")[1].split(");")[0]))
            self.assertIn("team=first",spec["note"])
            return spec["data"]
        for agg,n in (("sum",6),("mean",3),("min",2),("max",4)):
            self.assertEqual(read(agg),[[n,None],[None,0]])
        self.assertEqual(read("count"),[[2,None],[0,1]])
        for agg in (None,""):
            with self.assertRaises(ValueError):
                read(agg)
        for where in ([("missing","a")],[("team","none")]):
            with self.assertRaises(ValueError):
                render.csv_view(path,["date","value"],"Example",True,"en",where=where)
        path.write_text("date,key,value,keep,team\n1,F,1e308,Y,first\n1,F,1e308,Y,first\n")
        with self.assertRaises(ValueError):
            read("sum")
        self.assertEqual(read("mean"),[[1e308]])
        with self.assertRaises(ValueError):
            render.csv_view(path,None,"Example",True,"en",agg="max")

    def test_rates_columns_and_filter(self):
        import render,json
        f=self.root/"parts.csv"
        head="line,model,ok,total,stage,extra\n"
        f.write_text(head+"S,X,3,10,T,private\nS,X,5,5,T,secret\nS,X,20,21,R,private\nN,Total,0,0,T,private\n")
        out=self.root/"counts.html"
        cols=["line","model","ok","total"]
        with patch.object(sys,"argv",["render.py",str(out),"--lang","en","--rates",str(f),
                          "--columns",*cols,"--where","stage","T"]):
            self.assertEqual(render.main(),0)
        text=out.with_suffix(".fragment.html").read_text()
        self.assertNotIn("private",text)
        self.assertNotIn("secret",text)
        spec=json.loads(json.loads(text.split("JSON.parse(")[1].split(");")[0]))
        self.assertEqual(spec["data"],[{"r":"S","c":"X","a":8,"b":15},{"r":"N","c":"Total","a":0,"b":0}])
        self.assertNotEqual(spec["total"],"Total")
        self.assertIn("ok / total",spec["note"])
        for row in ("A,X,5,4","A,X,-1,4","A,X,,4","A,X,1.2,4","A,X,1,NaN","A,,1,4",
                    "A,X,3,9007199254740992","A,X,1,0","A,X,0,999999999999999999999"):
            f.write_text(head+row+",Y,x\n")
            with self.assertRaises(ValueError):
                render.csv_view(f,cols,"Counts",False,"en",rates=True)

    def test_csv_mapping_and_common_base(self):
        import render, json, io
        f = self.root / "rows.csv"
        f.write_text("t,tag,value,note\n11,A,50,SECRET\n2,A,40,PRIVATE\n2,B,25,SECRET\n7,B,0,SECRET\n")
        fields = ["t","tag","value"]
        def load(**opts):
            src = render.csv_view(f, None, "title", not opts.get("matrix"), "en",
                                  long_fields=fields, source="a </script>", **opts)
            self.assertNotIn("SECRET", src)
            self.assertEqual(src.count("</script>"), 1)
            return json.loads(json.loads(src.split("JSON.parse(")[1].split(");")[0]))
        spec = load(indexed=True)
        self.assertTrue(spec["indexed"])
        self.assertEqual(spec["x"], [2,7,11])
        self.assertEqual([p["data"] for p in spec["panels"]], [[40,None,50],[25,0,None]])
        heat = load(matrix=True)
        self.assertEqual(heat["rows"], ["2","7","11"])
        self.assertEqual(heat["data"], [[40,25],[None,0],[50,None]])
        for text in ("2,A,1\n2,A,3", "2,A,0\n3,A,3", "2,A,\n3,A,3", "2,A,1\n3,,1",
                     "1,A,5\n3,B,1", "2,A,-3\n4,A,1", "1,A,1e-308\n3,A,1e308"):
            f.write_text("t,tag,value\n"+text)
            with self.assertRaises(ValueError):
                load(indexed=True)
        out = self.root / "measure.html"
        stdin = io.TextIOWrapper(io.BytesIO(b"\xef\xbb\xbfx,y\n4,1\n6,\n4,0\n"))
        with patch.object(sys, "stdin", stdin), patch.object(sys, "argv", ["render.py", str(out), "--points", "-"]):
            self.assertEqual(render.main(), 0)
        stdin.close()
        src = out.with_suffix(".fragment.html").read_text()
        self.assertIn("ui.plot(source)", src)
        self.assertIn("[[4.0,1.0],[6.0,null],[4.0,0.0]]", src)

    def test_clock_month_spacing_thresholds_and_empty_cells(self):
        import json, render
        f = self.root / "series.csv"
        def load(body,**kwargs):
            f.write_text("k,value\n"+body.replace("/","\n"))
            text = render.csv_view(f,None,"example",True,"en",**kwargs)
            return json.loads(json.loads(text.split("JSON.parse(")[1].split(");")[0]))
        a = load("09:14,12/09:01,0/08:57,-8/09:03,",above=0,gap=7)
        self.assertEqual(a["x"],[537,541,543,554])
        self.assertEqual(a["panels"][0]["data"],[-8,0,None,12])
        self.assertEqual(a["panels"][0]["target"],0)
        self.assertEqual(a["durationUnit"]," min")
        m = load("2026-02,1/2025-11,2",below=10)
        self.assertEqual(m["x"][1]-m["x"][0],3)
        for bad in ["2025-13,1/2025-12,2", "24:00,1/10:00,2","11:60,1/11:12,2",
                    "09:00,1/9:00,2","A,1/B,1","09:12,1/9,2"]:
            with self.assertRaises(ValueError):
                load(bad,gap=7)
        for invalid in [dict(above=0,indexed=True),dict(above=1,below=1),dict(gap=0),dict(gap=float("nan"))]:
            with self.assertRaises(ValueError):
                load("0,1/2,1",**invalid)
        self.assertEqual(render.figure_source("scene","{}",source="</script>").count("</script>"),1)

    def test_verify_page_is_read_only(self):
        import render, io
        source = self.root / "page.html"
        source.write_bytes(b"<!doctype html><h1>original page</h1>")
        fragment = source.with_suffix(".fragment.html")
        fragment.write_bytes(b"prior source")
        for option in (["--verify"], ["--png"], ["--one-page"], ["--test", "()=>true"]):
            with patch.object(sys, "argv", ["render.py", str(source), *option]), \
                 patch("render.subprocess.run") as child:
                child.return_value.returncode = 1
                self.assertEqual(render.main(), 1)
                cmd = child.call_args.args[0]
                self.assertIn("--offline", cmd)
                self.assertIn(str(source), cmd)
                self.assertEqual(cmd[cmd.index(str(source))+1:], [] if option==["--verify"] else option)
        for wrong in (["--app"], ["--verify", "--title", "xx"], ["--verify", "--auto-dir"]):
            with patch.object(sys, "argv", ["render.py", str(source), *wrong]), \
                 patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"  \n"))), \
                 patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                render.main()
        self.assertEqual(source.read_bytes(), b"<!doctype html><h1>original page</h1>")
        self.assertEqual(fragment.read_bytes(), b"prior source")

    def test_app_round_trip(self):
        import io, render
        out = self.root / "app.html"
        example = b'<label for="r">N <span data-for="r"></span></label><input id="r" type="range">'
        with io.TextIOWrapper(io.BytesIO(example)) as data, patch.object(sys, "stdin", data), patch.object(
            sys, "argv", ["render.py", str(out), "--app", "--lib", "d3"]
        ):
            self.assertEqual(render.main(), 0)
        src = out.with_suffix(".fragment.html")
        text = src.read_text(encoding="utf-8")
        self.assertEqual(text.count(render.APP_MARK), 1)
        self.assertIn("window.UI =", out.read_text(encoding="utf-8"))
        self.assertNotIn("window.UI =", render.render(example.decode(), "Form"))
        for extra in ([], ["--app"]):
            with patch.object(sys, "argv", ["render.py", str(src), str(out), *extra]):
                self.assertEqual(render.main(), 0)
            page = out.read_text(encoding="utf-8")
            self.assertEqual(page.count('data-viz-lib="d3"'), 1)
            self.assertEqual(page.count(render.APP_MARK), 1)
            self.assertEqual(page.count("window.UI ="), 1)
        for other in (["--kind", "scene"], ["--bar", "-"]):
            with patch.object(sys, "argv", ["render.py", str(out), "--app", *other]), \
                 patch.object(sys, "stderr", io.StringIO()) as stderr, self.assertRaises(SystemExit):
                render.main()
            self.assertIn("--app expects", stderr.getvalue())

    def test_figure_summary_cli(self):
        import io, render
        out = self.root / "chart.html"
        for kind in ("bridge", "echarts", "plot"):
            with io.TextIOWrapper(io.BytesIO(b"{}")) as data, patch.object(sys, "stdin", data), patch.object(
                sys, "argv", ["render.py", str(out), "--kind", kind, "--summary", "</script>", "--source", "x"]
            ):
                self.assertEqual(render.main(), 0)
            src = out.with_suffix(".fragment.html").read_text(encoding="utf-8")
            self.assertEqual(src.count("</script>"), 1)
            self.assertIn("takeaway:summaryCaption", src)
            self.assertIn("sourceCaption", src)

    def test_bar_row_differences_before_grouping(self):
        import json, render
        f = self.root / "adjustments.csv"
        def read(body, **opts):
            f.write_text(body,encoding="utf-8")
            raw=render.csv_view(f, ["place","received"], "Net", False, "en",
                                chart="bar", minus="spent", sort="desc", **opts)
            self.assertNotIn("PRIVATE", raw)
            return json.loads(json.loads(raw.split("JSON.parse(")[1].split(");")[0]))
        rows="place,spent,received,note\nY,1,1,PRIVATE\nZ,0.1,0.3,PRIVATE\nX,2,1,PRIVATE"
        points=[{"x":"Z","y":0.2},{"x":"Y","y":0},{"x":"X","y":-1}]
        self.assertEqual(read(rows)["points"],points)
        batch=rows+"\nX,0,2,PRIVATE"
        got=read(batch,agg="sum")
        self.assertEqual(got["points"],[{"x":"X","y":1}]+points[:2])
        self.assertEqual(got["y"],"received − spent")
        self.assertEqual(read(batch,agg="mean",where=[["place","X"]])["points"],[{"x":"X","y":0.5}])
        for bad in [rows+"\nZ,,3,text", rows+"\nX,0,,text", rows+"\nY,1e309,1e309,text"]:
            with self.assertRaises(ValueError):read(bad,agg="sum")
        with self.assertRaises(ValueError):read(rows,agg="count")
        with self.assertRaises(ValueError):read(batch)
        with self.assertRaises(ValueError):
            render.csv_view(f,["place","received"],"Net",False,"en",chart="bar",minus="received")

    def test_time_grid_gaps_are_explicit_and_bounded(self):
        import json, render
        f = self.root / "period.csv"
        def read(body, every=None, trend=False, **kw):
            f.write_text(body, encoding="utf-8")
            src = render.csv_view(f, None, "test", trend, "en", chart=None if trend else "line", every=every, **kw)
            return json.loads(json.loads(src.split("JSON.parse(")[1].split(");")[0]))
        leap = "t,n\n2024-03-02,3\n2024-02-28,0\n2024-03-01,\n"
        self.assertEqual(read(leap)["series"], [["n",[0,None,3]]])
        line = read(leap,"day")
        self.assertEqual(line["series"], [["n",[0,None,None,3]]])
        self.assertEqual(line["labels"], ["2024-02-28","2024-02-29","2024-03-01","2024-03-02"])
        self.assertEqual(line["positions"][-1]-line["positions"][0],3)
        trend = read(leap, "day", True)
        self.assertEqual(trend["dates"],line["labels"])
        self.assertEqual(trend["panels"][0]["data"],[0,None,None,3])
        wide = "t,a,b\n2024-01,0,3\n2023-11,5,4"
        monthly = read(wide,"month",True)
        self.assertEqual(monthly["labels"],["2023-11","2023-12","2024-01"])
        self.assertEqual(monthly["x"][-1]-monthly["x"][0],2)
        self.assertEqual([v["data"] for v in monthly["panels"]],[[5,None,0],[4,None,3]])
        raw = "t,name,n\n2025-02,a,0\n2024-12,b,8\n2025-02,a,2"
        self.assertEqual(read(raw,"month",long_fields=["t","name","n"],agg="sum")["series"],
                         [["a",[None,None,2]],["b",[8,None,None]]])
        for text,ev,opts in [(wide,"day",{}),(leap,"month",{}),("t,n\n1,3\n2,4","day",{}),
                             ("t,v\n0001-01-01,4\n9999-01-01,5","day",{}),
                             ("t,v\n2025-02,5\n2025-04,9","month",dict(mark="rise"))]:
            with self.assertRaises(ValueError):
                read(text,ev,**opts)
        with self.assertRaisesRegex(ValueError,"--every"):
            render.csv_view(f,None,"test",False,"en",chart="bar",every="day")

    def test_plot_csv_and_named_filters(self):
        import json, render
        f = self.root / "source.csv"
        def view(body, **opts):
            f.write_text(body, encoding="utf-8")
            source = render.csv_view(f, opts.pop("columns", None), "test", False, "en", **opts)
            self.assertEqual(source.count("</script>"), 1)
            self.assertNotIn("PRIVATE", source)
            return json.loads(json.loads(source.split("JSON.parse(")[1].split(");")[0]))

        source = "t,g,v,other\n2026-02-03,b,2,PRIVATE\n2026-02-01,a,0,PRIVATE\n2026-02-03,b,3,PRIVATE"
        line = view(source, chart="line", long_fields=["t", "g", "v"], agg="sum")
        self.assertEqual(line["series"], [["b", [None, 5]], ["a", [0, None]]])
        self.assertEqual(line["positions"][1]-line["positions"][0], 2)
        dots = view("t,g,v,ID,other\n1,a,4,001,PRIVATE\n1,b,5,007,PRIVATE",
                    columns=["t", "v"], chart="dot", by="g", label="ID", mark="max")
        self.assertEqual(dots["points"][-1], {"x":1, "y":5, "label":"007", "group":"b"})
        bars = view("k,n\nA,-2\nB,\nC,0\nD,4", chart="bar", sort="desc")
        self.assertEqual([p["y"] for p in bars["points"]], [4, 0, -2, None])
        for body, opts in [
            ("t,v\n1,\n2,", dict(chart="dot")), ("t,v\n1,inf", dict(chart="bar")),
            ("t,v\n1,2\n1,3", dict(chart="bar")), ("t,v\n2026-02-30,2\n2026-02-28,3", dict(chart="line")),
            ("t,v\n1,3", dict(chart="box", sort="asc")), ("t,v\n1,3", dict(chart="bar", indexed=True)),
            ("t,v\n1,3", dict(chart="dot", by="absent")), ("t,v\n1,3", dict(filters=["hidden"])),
        ]:
            with self.subTest(body=body, opts=opts), self.assertRaises(ValueError):
                view(body, **opts)
        f.write_text("ID,group,type,note\n01,B,a,PRIVATE\n02,C,b,PRIVATE\n", encoding="utf-8")
        fragment = render.csv_view(f, ["type","ID","group"], "test", False, "en", filters=["group","type","group"])
        self.assertIn("filters:[2, 0]", fragment)
        self.assertNotIn("PRIVATE", fragment)

    def test_reusable_csv_operations(self):
        import json, render
        f = self.root / "measure.csv"
        def read(body, **kw):
            f.write_text(body, encoding="utf-8")
            src = render.csv_view(f, kw.pop('columns', None), "Test", False, "en", **kw)
            return json.loads(json.loads(src.split("JSON.parse(")[1].split(");")[0]))

        data = "zone,part,total\nA,4,5\nA,1,15\nB,0,0\nC,1,16\nD,0,3"
        s = read(data, rates=True, sort="asc")
        self.assertEqual([(p["x"],p["display"]) for p in s["points"]],
                         [("D","0.0%"),("C","6.3%"),("A","25.0%"),("B","—")])
        self.assertEqual(s["points"][2]["counts"], [5,20])
        for agg, expected in (("sum",5), ("mean",2.5), ("min",1), ("max",4), ("count",2)):
            s = read(data, chart="bar", columns=["zone","part"], agg=agg, sort="desc")
            self.assertEqual(s["points"][0], {"x":"A", "y":expected})
        counted = read("key,v\nA,one\nB,\nA,three", chart="bar", agg="count")
        self.assertEqual([p["y"] for p in counted["points"]], [2,0])
        r = "day,a,b\n2024-03-01,20.3,60\n2024-02-28,50.9,40\n2024-02-29,,32\n2024-03-02,19.2,19"
        for direction, idx, val in (("rise",2,28),("drop",3,-41)):
            e = read(r, chart="line", mark=direction)
            self.assertEqual([e["change"][k] for k in ("series","index","delta")], [1,idx,val])
        s = read("t,a\n0,5.8\n1,5.1\n2,4.4", chart="line", mark="drop")
        self.assertEqual((s["change"]["index"],s["change"]["delta"]), (1,-.7))
        for body, kw in (
            ("t,v\n1,5\n2,\n3,0", dict(chart="line",mark="drop")),
            ("t,v\n1,5\n2,5", dict(chart="line",mark="rise")),
            ("t,v\n1,1\n2,5", dict(chart="dot",mark="rise")),
            ("t,v\n1,1\n2,5", dict(chart="box",agg="sum")),
            ("g,p,n\n1,6,2", dict(rates=True)),
            (data, dict(rates=True, columns=["zone","total","total"])),
            ("g,h,p,n\na,b,2,3", dict(rates=True,sort="desc")),
        ):
            with self.subTest(options=kw), self.assertRaises(ValueError):
                read(body, **kw)

    def test_browser_library_selection(self):
        import render
        data = render.embedded_data("source", {"name": "d3.pie() Plot.plot() VizCharts.load() </script>"})
        sample = ('<p>Plot.plot</p><script type="application/json">{"tip":"echarts.init()"}</script>'
                  '<template><script>d3.pie()</script></template><script>\n' + data + 'VizCharts.fmt.number(5)</script>')
        self.assertEqual(render.chart_libraries(sample), (set(), False))
        for calls, expected in [
            ("Plot.dot([])", ["d3","plot"]), ("d3.extent([])", ["d3"]),
            ("VizCharts.mount(el, {})", ["echarts"]), ("echarts.registerMap()", ["echarts"]),
            ("d3.sum([]);Plot.plot();VizCharts.load()", ["d3","plot","echarts"]),
        ]:
            page = render.render("<script>" + calls + "</script>", "test")
            import re
            self.assertEqual(re.findall(r'<script data-viz-lib="(\w+)">', page), expected)
            self.assertNotIn("cdn.jsdelivr.net/npm/echarts", page)
        self.assertEqual(render.chart_libraries('<!-- visualize-libs plot -->\n<p id="chart"></p>')[0], {"d3","plot"})

    def test_runtime_and_figure_tree_shaking(self):
        import render
        simple = render.render("<p id=\"x\">hi</p>", "test", "en")
        self.assertIn(".table :is(th,td)", simple)
        self.assertNotIn("VizCalendar", simple)
        self.assertNotIn("globalThis.Tweak", simple)
        self.assertNotIn("data-viz-design-api", simple)
        self.assertNotIn("writeDraft", simple)
        self.assertNotIn(".viz-tweak-entry", simple)
        design = render.render('<div data-tweak></div>', "test", "en")
        self.assertIn('<script data-viz-design-api="1">', design)
        self.assertIn("globalThis.Tweak", design)
        self.assertNotIn("window.UI =", design)
        self.assertNotIn('fetch(location.pathname', design)
        self.assertNotIn("globalThis.VizCharts", simple)
        self.assertIn("initAnnotations", simple)
        self.assertLess(len(simple.encode()), 120_000)
        calendar = render.render(render.figure_source("calendar", '{"events":[]}'), "test", "en")
        self.assertIn("class VizCalendar", calendar)
        self.assertNotIn("class VizFlameChart", calendar)
        self.assertNotIn("scanIcons", calendar)
        line = render.render(render.figure_source("line", '{title:"T",labels:["a"],series:[[1]]}'), "test", "en")
        self.assertIn("function line(", line)
        self.assertIn("function plot(", line)
        self.assertNotIn("function graph(", line)
        self.assertLess(len(line.encode()), 130_000)
        self.assertIn(".vf-point-label", line)
        self.assertIn(".vf-date-step", line)
        self.assertIn(".vf-swatch", line)
        self.assertIn(".vf-line-info :is(select,.vf-date-control)", line)
        self.assertNotIn(".vf-viewer", line)
        mixed = render.render("<script>Viz.line(a); Viz.viewport(b)</script>", "Both")
        self.assertIn(".vf-viewer", mixed)
        dash = render.render(render.APP_MARK + "\n<dash-table id=\"t\"></dash-table>", "test", "en")
        self.assertIn("class DashTable", dash)
        self.assertNotIn("class VizCalendar", dash)

    def test_app_starter_and_helper_bundle(self):
        import render
        template = (render.ROOT / "templates" / "app-starter.html").read_text(encoding="utf-8")
        errors, _ = render.check_fragment(template)
        self.assertEqual(errors, [])
        page = render.render(render.APP_MARK + "\n" + template, "starter", "zh-CN")
        self.assertIn("function line(", page)
        self.assertIn("dash-tabs", page)
        helper = render.render('<script>const safe=Viz.esc("x");</script>', "test", "en")
        self.assertIn("globalThis.Viz=Object.freeze({...extras, esc})", helper)
        self.assertNotIn(".vf {", helper)
        self.assertNotIn("function line(", helper)
        self.assertLess(len(helper.encode()), 100_000)
        self.assertNotIn("lucide.min.js", page)
        inert = ('<p>UI.id</p><template><script>UI.live(draw)</script></template>'
                 '<script type="application/json">"UI.drag"</script><script>\n'
                 + render.embedded_data("csvRows", [{"label": "UI.id()"}]) + '</script>')
        self.assertNotIn("window.UI =", render.render(inert, "Data"))
        self.assertNotIn("window.UI =", render.render("<script>const drawUI=1,$UI=2,UI2=3</script>", "Names"))
        for call in ("UI.id('x')", "UI.live(draw)", "UI.drag(canvas, move)", "const { id } = UI",
                     "const ui = UI; ui.id('x')", 'UI["id"]("x")', "UI?.id('x')"):
            src = f'<script type="module">{call}</script>'
            auto = render.render(src, "Tools")
            self.assertEqual(auto.count("window.UI ="), 1)
            self.assertNotIn(":where(.row)", auto)
            self.assertEqual(render.render(render.APP_MARK + "\n" + src, "App").count("window.UI ="), 1)
        for src in ['<i data-lucide="search"></i>', '<script>window.vizRefreshIcons()</script>']:
            self.assertIn("lucide.min.js", render.render(src, "Icons"))

    def test_series_groups_metrics_and_missing_values(self):
        import json, render
        path = self.root / "samples.csv"
        path.write_text("t,city,x,y,hidden\n2026-03,B,0,12,secret\n2026-01,A,6,,secret\n"
                        "2026-01,B,,1,secret\n2026-03,A,4,7,secret\n", encoding="utf-8")
        metrics = [["x","Share","%"],["y","Count",""]]
        def view(cols=("t","city"), **options):
            return render.csv_view(path, list(cols), "A</script>", False, "en", chart="series",
                                   metrics=options.pop("metrics", metrics), **options)
        def parse(fragment):
            return json.loads(json.loads(fragment.split("const source=JSON.parse(")[1].split(");\n")[0]))

        report = []
        fragment = view(every="month", report=report, source="Local", summary="A < B")
        self.assertTrue(fragment.startswith(render.APP_MARK + "\n"))
        self.assertNotIn("<svg", fragment)
        self.assertEqual(fragment.count("</script>"), 1)
        self.assertNotIn("secret", fragment)
        self.assertEqual(render.check_fragment(fragment), ([], []))
        spec = parse(fragment)
        self.assertEqual(spec["title"], "A</script>")
        self.assertEqual(spec["note"], "Source · Local")
        self.assertEqual(spec["takeaway"], "A < B")
        self.assertEqual(spec["names"], ["B", "A"])
        self.assertEqual(spec["labels"], ["2026-01", "2026-02", "2026-03"])
        self.assertEqual(spec["metrics"][0]["data"], [[None,None,0], [6,None,4]])
        self.assertEqual(spec["metrics"][1]["data"], [[1,None,12], [None,None,7]])
        self.assertEqual(len(report), 2)
        self.assertIn("A · 2026-01 · 6", report[0])
        self.assertIn("B · 2026-03 · 12", report[1])
        subset = parse(view(where=[("city","A")]))
        self.assertEqual(subset["names"], ["A"])
        self.assertEqual(subset["positions"][1]-subset["positions"][0], 2)
        for bad in [dict(metrics=[]), dict(metrics=metrics*2), dict(metrics=[["city","City",""]]),
                    dict(metrics=[["x","v","%"], ["y","v","kg"]]),
                    dict(metrics=[["z","Z",""]]), dict(metrics=[["x"," ",""]]), dict(mark="min"),
                    dict(unit="%"), dict(cols=("t",)), dict(cols=("city", "city"))]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                view(**bad)
        path.write_text("t,city,x,y\n1,A,0,1\n1,A,-6,\n10,A,3,4\n2,B,,-9\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            view()
        combined = parse(view(agg="sum"))
        self.assertEqual(combined["labels"], ["1","2","10"])
        self.assertEqual(combined["metrics"][0]["data"][0], [-6,None,3])
        self.assertEqual(combined["metrics"][1]["data"][1], [None,-9,None])
        for body in ["1,A,1,\n2,A,2,", "1,A,NaN,1\n2,A,2,3", "1,,0,2\n2,A,5,1",
                     "1,A,1,2\n2,B,3,4\n3,C,5,6\n4,D,1,2\n5,E,3,4\n6,F,5,6\n7,G,8,9"]:
            path.write_text("t,city,x,y\n" + body)
            with self.subTest(body=body), self.assertRaises(ValueError):
                view()

    def test_check_full_html_suggests_verify(self):
        import render
        page = self.root / "rendered.html"
        page.write_text("<!doctype html><html><body><p>x</p></body></html>", encoding="utf-8")
        with self.assertRaises(SystemExit) as error:
            render.read_fragment(page)
        self.assertIn("--verify", str(error.exception))

    def test_local_media_embedding(self):
        import base64
        import render
        assets = self.root / "assets"
        assets.mkdir()
        (assets / "pic.png").write_bytes(b"png-data")
        (assets / "clip.mp4").write_bytes(b"mp4-data")
        source = ('<div id="demo"><img src="assets/pic.png" alt="x">'
                  '<img src="https://example.com/a.png"><img src="data:image/png;base64,AAAA">'
                  "<video poster='assets/pic.png'><source src=\"assets/clip.mp4\"></video>"
                  '<image href="assets/pic.png"></image></div>')
        embedded = render.embed_media(source, self.root)
        png = "data:image/png;base64," + base64.b64encode(b"png-data").decode()
        mp4 = "data:video/mp4;base64," + base64.b64encode(b"mp4-data").decode()
        self.assertEqual(embedded.count(png), 3)
        self.assertIn(f'src="{mp4}"', embedded)
        self.assertIn('src="https://example.com/a.png"', embedded)
        self.assertIn('src="data:image/png;base64,AAAA"', embedded)
        for bad in ('<img src="assets/missing.png">', '<img src="../x.png">', '<img src="assets/a.txt">'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                render.embed_media(bad, self.root)
        script = '<script>const x=\'<img src="assets/pic.png">\'</script>'
        self.assertEqual(render.embed_media(script, self.root), script)

    def test_uv_cache_depends_on_install_location(self):
        with patch.object(run, "ROOT", self.root), patch("run.shutil.which", return_value="uv"), \
                patch("run.subprocess.run") as call:
            call.return_value.returncode = 0
            run.prepare(False)
            self.assertNotIn("--no-cache", call.call_args.args[0])
        home = self.root / "home"
        root = home / ".agents" / "skills" / "visualize"
        python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python.parent.mkdir(parents=True)
        python.touch()
        with patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home)), \
                patch.object(run, "ROOT", root), patch("run.shutil.which", return_value="uv"), \
                patch("run.subprocess.run") as call:
            call.return_value.returncode = 0
            run.prepare(False)
            self.assertIn("--no-cache", call.call_args.args[0])


@unittest.skipUnless(os.environ.get("VISUALIZE_TEST_BROWSER") == "1", "set VISUALIZE_TEST_BROWSER=1 with Playwright and Chromium")
class Charts(unittest.TestCase):
    """Exercise actual standalone pages with no network or persistent browser state."""

    @classmethod
    def setUpClass(cls):
        import json
        from playwright.sync_api import sync_playwright
        from check_page import METRICS
        import render
        cls.driver = sync_playwright().start()
        cls.addClassCleanup(cls.driver.stop)
        cls.browser = cls.driver.chromium.launch()
        cls.addClassCleanup(cls.browser.close)
        cls.generate = staticmethod(lambda kind, cfg: render.render(
            render.figure_source(kind, cfg if isinstance(cfg, str) else json.dumps(cfg, ensure_ascii=False)), kind, "en"
        ))
        cls.metrics = METRICS

    def render(self, kind, cfg, width=320, theme="light"):
        return self.open_page(self.generate(kind, cfg), kind, width, theme)

    def open_page(self, html, kind, width=320, theme="light"):
        page = self.browser.new_page(viewport=dict(width=width, height=720), has_touch=width<=360,
                                     reduced_motion="reduce", color_scheme=theme, service_workers="block")
        self.addCleanup(page.context.close)
        page.route("**/*", lambda route: route.abort())
        errors = []
        page.on("pageerror", lambda ex: errors.append(str(ex)))
        page.set_default_timeout(3000)
        page.set_content(html)
        page.evaluate("document.fonts.ready")
        page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(() => ok())))")
        self.assertFalse(errors, errors)
        m = page.evaluate(self.metrics)
        self.assertLessEqual(m["width"], width+1)
        for k in ("clipped", "hits", "invalid", "errors", "smallLabels", "contrast"):
            self.assertFalse(m[k], (kind, k, m[k]))
        self.assertTrue(m["blocks"] or m["charts"])
        return page

    def app(self, fragment, width=320, theme="light"):
        import render
        p = self.browser.new_page(viewport=dict(width=width, height=720), color_scheme=theme,
                                  has_touch=width <= 360, service_workers="block")
        self.addCleanup(p.context.close)
        p.route("**/*", lambda route: route.abort())
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertFalse(errors, errors))
        p.set_default_timeout(3000)
        p.set_content(render.render(render.APP_MARK + "\n" + fragment, "Form", "en"))
        p.evaluate("document.fonts.ready")
        self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), width)
        return p

    def test_comparison_pages_preserve_shared_and_local_state(self):
        from check_page import PROBE
        html = """<label>n <input type="range" id="n" min="1" max="9" value="2"></label>
          <div class="viz-compare" data-active-variant="B" aria-label="Views">
          <section data-variant="A"><input id="memo" value="first"></section>
          <section data-variant="B"><div style="height:120px">B</div><output id="out"></output></section>
          <section data-variant="C">C</section></div><p id="after">End</p>
          <script>UI.live(()=>UI.id("out").textContent=2*UI.id("n").value)</script>"""
        for width in [320,800]:
            p=self.app(html,width,"dark" if width==320 else "light")
            panel=p.get_by_role("tabpanel")
            tabs=p.get_by_role("tab")
            self.assertEqual(tabs.count(),3)
            self.assertEqual(panel.count(),1)
            self.assertTrue(panel.inner_text().startswith("B"))
            after=p.locator("#after").bounding_box()["y"]
            tabs.nth(1).focus()
            p.keyboard.press("ArrowLeft")
            self.assertTrue(tabs.first.evaluate("e=>document.activeElement===e"))
            p.locator("#memo").fill("saved")
            p.locator("#n").fill("6")
            tabs.first.focus()
            p.keyboard.press("End")
            self.assertEqual(panel.inner_text(),"C")
            p.keyboard.press("ArrowLeft")
            self.assertEqual(panel.locator("output").inner_text(),"12")
            self.assertTrue(tabs.nth(1).evaluate("e=>document.activeElement===e"))
            if width==320:tabs.first.tap()
            else:tabs.first.click()
            self.assertEqual(panel.locator("#memo").input_value(),"saved")
            self.assertEqual(p.locator("#n").input_value(),"6")
            self.assertAlmostEqual(p.locator("#after").bounding_box()["y"],after,delta=.5)
            checks=p.evaluate(PROBE)
            self.assertTrue(any(x.get("type")=="views" and "3/3" in x["summary"] for x in checks),checks)
            self.assertEqual(panel.locator("#memo").input_value(),"saved")
            self.assertFalse(p.evaluate(self.metrics)["controlHits"])
            p.evaluate("document.querySelector('dash-tabs').value='B'")
            self.assertEqual(panel.locator("output").inner_text(),"12")
            p.evaluate("document.querySelector('[role=tab]').removeAttribute('aria-controls')")
            self.assertTrue(any(x.get("failure") for x in p.evaluate(PROBE)))

    def test_documented_comparison_snippets(self):
        root=Path(__file__).resolve().parents[1]/"skills/visualize"
        guide=(root/"SKILL.md").read_text(encoding="utf-8")
        example=guide.split("--app --verify <<'HTML'\n",1)[1].split("\nHTML\n",1)[0]
        p=self.app(example,360)
        self.assertIn("10",p.get_by_role("tabpanel").inner_text())
        p.locator("#n").fill("6")
        p.get_by_role("tab").last.tap()
        self.assertIn("24",p.get_by_role("tabpanel").inner_text())
        p.get_by_role("tab").first.tap()
        self.assertIn("30",p.get_by_role("tabpanel").inner_text())
        guide=(root/"references/runtime-api.md").read_text(encoding="utf-8")
        example=guide.split("### dash-tabs\n",1)[1].split("```html\n",1)[1].split("\n```",1)[0]
        p=self.app(example,800,"dark")
        self.assertEqual(p.locator("#dot").get_attribute("cx"),"80")
        p.get_by_role("tab").first.focus()
        p.keyboard.press("ArrowRight")
        self.assertEqual(p.locator("#dot").get_attribute("cx"),"160")
        p.keyboard.press("Home")
        self.assertEqual(p.locator("#dot").get_attribute("cx"),"80")

    def test_same_diagram_recipe_keeps_the_other_parameter(self):
        root=Path(__file__).resolve().parents[1]/"skills/visualize"
        guide=(root/"SKILL.md").read_text(encoding="utf-8")
        src=guide.split("--kind scene --verify <<'FIG'\n",1)[1].split("\nFIG\n",1)[0]
        for w in (320,800):
            p=self.render("scene",src,w)
            def positions():
                return p.locator("svg.vf-paper circle").evaluate_all("els=>els.map(c=>+c.getAttribute('cx'))")
            self.assertEqual(positions(),[20,70])
            slider=p.locator("input[type=range]")
            slider.fill("60")
            p.get_by_role("button",name="加倍").click()
            self.assertEqual(positions(),[20,140])
            self.assertIn("120 cm",p.locator("svg.vf-paper").text_content())
            p.get_by_role("button",name="原值").click()
            self.assertEqual(slider.input_value(),"60")
            self.assertEqual(positions(),[20,80])
            self.assertFalse(p.evaluate(self.metrics)["partial"])

    def test_readout_width_does_not_move_a_shared_drawing(self):
        from check_page import PROBE
        spec="""{controls:{mode:["Phase",["Start","Finish"],0]},draw({mode},ui){
          ui.stats([["Phase",mode?"Finish":"Start"],["Distance","67 km"],["Unit","m"],
                    ["Speed","4.5 km/h"],["Result",mode?"Over limit":"OK"]])
          const d=ui.paper(240,100)
          d.circle(mode?150:50,40,10)
        }}"""
        for width in [320,360,390,800]:
            p=self.render("scene",spec,width)
            def top():
                return p.locator(".vf-paper").bounding_box()["y"]
            initial=top()
            p.get_by_role("button",name="Finish").click()
            self.assertAlmostEqual(top(),initial,delta=1)
            p.get_by_role("button",name="Start").click()
            self.assertAlmostEqual(top(),initial,delta=1)
            def movement():
                return [x for x in p.evaluate(PROBE) if "diagram moved" in x["summary"]]
            self.assertFalse(movement())
            if width==360:
                p.add_style_tag(content=".vf:has(.vf-switch button:last-child[aria-pressed=true]) .vf-values{padding-bottom:40px}")
                self.assertTrue(movement())

    def test_diagram_wider_than_its_inner_frame(self):
        from check_page import PROBE
        p=self.app("""<div class="viz-compare">
        <div data-variant="Overview"><svg width="100%" height="90"></svg></div>
        <div data-variant="Detail">
          <div style="overflow-x:auto"><svg style="min-width:710px" height="100"></svg></div>
          <div style="overflow:hidden"><canvas style="width:650px;max-width:none"></canvas></div>
        </div></div>""",360)
        self.assertFalse(p.evaluate(self.metrics)["partial"])
        checks=p.evaluate(PROBE)
        self.assertTrue(any(x.get("review") and "Detail" in x["summary"] and "partial" in x["summary"]
                            for x in checks),checks)
        p.get_by_role("tab").last.tap()
        m=p.evaluate(self.metrics)
        self.assertEqual(m["width"],360)
        self.assertTrue(any(s.startswith("scroll svg") for s in m["partial"]),m["partial"])
        self.assertTrue(any(s.startswith("clip canvas") for s in m["partial"]),m["partial"])
        p.evaluate("""()=>{for(const e of document.querySelectorAll('canvas,svg')){e.style.minWidth='0';e.style.maxWidth='100%'}}""")
        self.assertFalse(p.evaluate(self.metrics)["partial"])

    def test_probe_inspects_inactive_view_and_returns(self):
        from check_page import PROBE
        p=self.app("""<div class="viz-compare">
          <section data-variant="Clean">OK</section>
          <section data-variant="Other"><output>NaN mm</output>
          <svg width="90" height="32" style="overflow:hidden"><text x="82" y="19">Overrun</text></svg>
          </section></div>""",360)
        self.assertFalse(p.evaluate(self.metrics)["invalid"])
        result=p.evaluate(PROBE)
        for key in ("invalid","clipped"):
            self.assertTrue(any(x.get("review") and "Other" in x["summary"] and key in x["summary"]
                                for x in result),result)
        self.assertEqual(p.get_by_role("tabpanel").inner_text(),"OK")
        self.assertFalse(any(x.get("failure") for x in result))

    def test_probe_activates_picker_before_reading_review(self):
        import render
        from check_page import PROBE
        picker = render.figure_source("pick", '{"columns":["A","B"],"rows":[["Trip","Rail","Bus"]]}')
        fragment = ('<div class="viz-compare"><section data-variant="Start"><figure>Overview</figure></section>'
                    '<section data-variant="Pick">' + picker + '</section></div>')
        page = self.open_page(render.render(fragment, "Choices", "en"), "picker", 360)
        probes = page.evaluate(PROBE)
        self.assertFalse(any(p.get("failure") for p in probes), probes)
        self.assertTrue(any(p.get("type")=="pick" and "Rail" in p["summary"] for p in probes), probes)
        self.assertEqual(page.get_by_role("tabpanel").inner_text(), "Overview")

    def test_comparisons_are_scoped_and_legacy_navigation_still_works(self):
        fragment = """<div class="viz-compare"><div data-variant="A">A</div><div data-variant="B">B</div></div>"""
        legacy = fragment.replace("viz-compare","viz-carousel")
        p=self.app(fragment*2+legacy+'<dash-tabs id="days"></dash-tabs>',360)
        self.assertTrue(p.evaluate("""()=>{const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);
          return ids.length===new Set(ids).size}"""))
        p.locator(".viz-compare").nth(1).get_by_role("tab",name="B").tap()
        self.assertEqual(p.get_by_role("tabpanel").all_inner_texts(),["A","B"])
        p.locator(".viz-carousel-next").click()
        self.assertEqual(p.locator(".viz-carousel").get_attribute("data-active-variant"),"B")
        p.evaluate("""()=>{const d=document.querySelector('#days');d.items=[{value:0,label:'Sun'},{value:1,label:'Mon'}];
            d.addEventListener('change',e=>window.selected=e.detail.value)}""")
        p.locator("#days [role=tab]").first.focus()
        p.keyboard.press("ArrowRight")
        p.keyboard.press("ArrowRight")
        self.assertEqual(p.evaluate("window.selected"),0)
        self.assertEqual(p.locator("#days [aria-selected=true]").inner_text(),"Sun")
        self.assertGreaterEqual(p.locator(".viz-carousel-next").bounding_box()["height"],44)
        p.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertEqual(p.locator(".viz-compare [role=tab]:visible").all_inner_texts(),["A","B"])
        self.assertFalse(p.locator(".viz-carousel-next").is_visible())
        self.assertEqual(p.locator(".viz-carousel-count").inner_text(),"2 / 2")

    def tweak_page(self, kind, width, lang="en", shared=True):
        import render
        html = """<div class="viz-KIND" aria-label="Tabs">
          <section data-variant="A"><div aria-label="Strip"></div></section>
          <section data-variant="B" hidden><div aria-label="Strip"></div></section>
          <section data-variant="Original" hidden>Read only</section>
          </div><script type="module">
          const states=[],tools=[],shared={compact:false};
          for(const el of document.querySelectorAll('[aria-label=Strip]')){
            const model={size:4,color:'#b4befe',mark:true,align:'l'};
            const draw=()=>{el.textContent=[model.size,model.color,model.mark,model.align].join(' · ')};
            draw();
            states.push(model);
            tools.push(new Tweak({container:el,onChange:draw})
              .addSlider(model,'size',{min:0,max:20,step:2,unit:'px',label:'Size',reference:'strip.size'})
              .addColorPicker(model,'color',{label:'Accent',reference:'--accent'})
              .addToggle(model,'mark',{label:'Mark'})
              .addSelect(model,'align',{label:'Align',options:[{label:'Left',value:'l'},{label:'Right',value:'r'}]}));
          }
          if(SHARED)tools.push(new Tweak({container:document.querySelector('.viz-KIND')})
            .addToggle(shared,'compact',{label:'Compact'}));
          window.example={states,tools,shared};
          </script>""".replace("KIND",kind).replace("SHARED",str(shared).lower())
        p = self.app(html, width, "dark" if width <= 360 else "light") if lang == "en" else self.open_page(
            render.render("<figure>" + html + "</figure>", "Model", lang), "design", width)
        self.assertEqual(p.locator(".viz-theme-bar .viz-tweaks-toggle").count(), 1)
        self.assertTrue(p.locator(".viz-tweaks-panel").is_hidden())
        return p

    def test_toolbar_icons_and_keyboard(self):
        for width,lang,side in ((800,"en",34),(320,"zh-TW",44)):
            p = self.tweak_page("carousel",width,lang)
            buttons = p.locator(".viz-theme-bar > button")
            names = ["Adjust design","Annotations","Switch to dark theme"] if lang=="en" else [
                "調整設計","批註","切換至黑暗主題"]
            self.assertEqual(buttons.evaluate_all("bs=>bs.map(b=>b.title)"), names)
            self.assertEqual(buttons.evaluate_all("bs=>bs.map(b=>b.getAttribute('aria-label'))"), names)
            self.assertEqual(buttons.all_inner_texts(),["","",""])
            self.assertTrue(buttons.evaluate_all("""(bs,side)=>bs.every(b=>{
              const r=b.getBoundingClientRect(),icon=b.querySelector('svg[aria-hidden=true]').getBoundingClientRect();
              return r.width===side && r.height===side && icon.width===16 && icon.height===16 &&
                Math.abs(icon.x+8-r.x-side/2)<1 && Math.abs(icon.y+8-r.y-side/2)<1;
            })""",side))
            buttons.first.focus()
            p.keyboard.press("Enter")
            self.assertEqual(buttons.first.get_attribute("aria-expanded"),"true")
            p.keyboard.press("Escape")
            p.keyboard.press("Tab")
            p.keyboard.press("Space")
            self.assertEqual(buttons.nth(1).get_attribute("aria-pressed"),"true")
            p.keyboard.press("Escape")
            buttons.last.press("Enter")
            self.assertNotEqual(buttons.last.get_attribute("title"),names[-1])
            self.assertEqual(buttons.last.get_attribute("title"),buttons.last.get_attribute("aria-label"))

    def test_tweak_isolation_preview_reset_and_draft(self):
        for kind,w in (("compare",320),("carousel",1100)):
            p = self.tweak_page(kind,w)
            ui = p.locator(".viz-tweaks-panel")
            toggle = p.locator(".viz-tweaks-toggle")
            toggle.click()
            preview = ui.locator(".viz-tweak-preview")
            reset = ui.locator(".viz-tweak-reset")
            size = ui.get_by_role("spinbutton")
            values = lambda: p.evaluate("[...example.states.map(s=>s.size),example.shared.compact]")
            def select(i):
                if kind == "compare":
                    p.get_by_role("tab").nth(i).click()
                else:
                    p.locator(".viz-carousel-select").select_option(str(i))
            self.assertEqual(ui.locator(".viz-tweak").count(),5)
            self.assertEqual(ui.locator(".viz-tweaks-scope strong").all_text_contents(),
                             ["Tabs › A","Shared settings"])
            size.fill("12")
            self.assertTrue(size.evaluate("e=>e===document.activeElement"))
            ui.get_by_role("switch",name="Compact").click()
            preview.click()
            self.assertEqual(values(),[4,4,False])
            self.assertTrue(size.is_disabled())
            self.assertTrue(ui.locator(".viz-tweak-feedback").is_disabled())
            p.keyboard.press("Escape")
            self.assertTrue(ui.is_visible())
            self.assertEqual(values(),[12,4,True])
            preview.click()
            select(1)
            self.assertEqual(values(),[12,4,True])
            self.assertEqual(size.input_value(),"4")
            self.assertEqual(preview.get_attribute("aria-pressed"),"false")
            ui.get_by_role("button",name="Increase Size").click()
            self.assertEqual(values(),[12,6,True])
            reset.first.click()
            self.assertEqual(values(),[12,4,True])
            size.fill("10")
            reset.last.click()
            self.assertEqual(values(),[12,10,False])
            ui.get_by_role("switch",name="Mark").click()
            ui.locator("select").select_option("r")
            preview.click()
            ui.locator(".viz-tweak-close").click()
            self.assertEqual(values(),[12,10,False])
            self.assertTrue(toggle.evaluate("e=>e===document.activeElement"))
            toggle.click()
            select(2)
            self.assertEqual(ui.locator(".viz-tweak").count(),1)
            self.assertEqual(preview.get_attribute("aria-disabled"),"true")
            select(0)
            self.assertEqual(size.input_value(),"12")
            ui.locator(".viz-tweaks-note").fill("Keep A <b>verbatim</b>")
            ui.locator(".viz-tweak-feedback").click()
            body = p.locator("dialog.viz-draft textarea")
            text = body.input_value()
            for part in ("Selected · Tabs › A","Tabs › A · Strip","Tabs › B · Strip",
                         "Size (strip.size)  4px → 12px","4px → 10px","On → Off",
                         "Left (l) → Right (r)","Keep A <b>verbatim</b>"):
                self.assertIn(part,text)
            self.assertNotIn("Compact",text)
            self.assertTrue(body.is_editable())
            self.assertFalse(p.locator("dialog b").count())
            p.keyboard.press("Escape")
            self.assertTrue(ui.is_visible())
            p.keyboard.press("Escape")
            self.assertTrue(ui.is_hidden())
            self.assertEqual(values(),[12,10,False])

    def test_tweak_entry_touch_and_disposal(self):
        from check_page import PROBE
        p = self.tweak_page("carousel",320,"zh-TW",shared=False)
        self.assertEqual(p.locator(".viz-carousel-next").get_attribute("aria-label"),"下一個方案")
        report = p.evaluate(PROBE)
        self.assertFalse([r for r in report if r.get("failure")],report)
        self.assertTrue({"carousel","tweak"} <= {r.get("type") for r in report})
        self.assertEqual(p.locator(".viz-carousel-count").inner_text(),"1 / 3")
        p.get_by_role("button",name="調整設計").tap()
        ui = p.locator(".viz-tweaks-panel")
        self.assertTrue(ui.locator("button,input,select,textarea").evaluate_all(
            "els=>els.every(e=>{const r=e.getBoundingClientRect();return r.width>=44&&r.height>=44})"))
        self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"),320)
        size = ui.get_by_role("spinbutton")
        size.fill("7")
        size.press("Enter")
        self.assertEqual(size.get_attribute("aria-invalid"),"true")
        size.press("Escape")
        self.assertEqual(size.input_value(),"4")
        size.fill("20")
        self.assertEqual(ui.get_by_role("slider").input_value(),"20")
        self.assertEqual(ui.locator(".viz-tweak-step").last.get_attribute("aria-disabled"),"true")
        ui.get_by_role("slider").press("ArrowLeft")
        self.assertEqual(size.input_value(),"18")
        color = ui.get_by_role("textbox",name="Accent HEX")
        color.fill("bad")
        color.press("Enter")
        self.assertEqual(color.get_attribute("aria-invalid"),"true")
        self.assertEqual(p.evaluate("example.states[0].color"),"#b4befe")
        color.fill("20AB77")
        color.press("Tab")
        self.assertEqual(color.input_value(),"#20ab77")
        self.assertEqual(ui.locator("[type=color]").input_value(),"#20ab77")
        self.assertIn("18 · #20ab77",p.locator("[aria-label=Strip]:visible").first.inner_text())
        ui.locator(".viz-tweak-feedback").tap()
        self.assertIn("Accent (--accent)  #b4befe → #20ab77",p.locator("dialog textarea").input_value())
        p.keyboard.press("Escape")
        p.locator(".viz-carousel-prev").tap()
        self.assertEqual(ui.locator(".viz-tweaks-empty").inner_text(),"此方案沒有可調選項")
        p.locator(".viz-carousel-next").tap()
        self.assertEqual(size.input_value(),"18")
        ui.locator(".viz-tweak-preview").tap()
        p.evaluate("example.tools.forEach(t=>t.dispose())")
        self.assertEqual(p.evaluate("example.states[0].size"),18)
        self.assertEqual(p.locator(".viz-tweaks-root,.viz-tweaks-toggle,[data-viz-design]").count(),0)

    def test_tweak_mobile_keeps_plot_in_view(self):
        import render
        from check_page import TWEAK_VIEW
        src = """<div style="height:300px">Above</div>
        <section id="design"><div id="chart"></div><div style="height:320px">Below</div></section>
        <script type="module">
          const root = UI.id("design"), style = {width:2};
          Viz.line({labels:['A','B','C'],series:[{name:'Output',data:[2,5,4]}]}, UI.id('chart'));
          const draw = () => root.querySelector('path[data-series]').style.strokeWidth = style.width;
          draw();
          new Tweak({container:root,onChange:draw}).addSlider(style,'width',{label:'Width',min:1,max:6});
        </script>"""
        for width,height in [(320,568),(390,844),(568,320),(640,360),(800,760)]:
            with self.subTest(width=width):
                p = self.open_page(render.render(src, "Design", "en"), "design")
                panel = p.locator(".viz-tweaks-panel")
                plot = p.locator(".vf-line-plot svg").first
                p.set_viewport_size(dict(width=width,height=height))
                p.locator(".viz-tweaks-toggle").tap()
                p.get_by_role("button",name="Increase Width").tap()
                rect, tray = plot.bounding_box(), panel.bounding_box()
                self.assertGreaterEqual(rect["y"], -1)
                if height < 400:
                    self.assertLessEqual(rect["x"]+rect["width"],tray["x"]+1)
                    self.assertLessEqual(rect["y"]+rect["height"],height+1)
                else:
                    self.assertLessEqual(rect["y"]+rect["height"],tray["y"]+1)
                self.assertLessEqual(tray["y"]+tray["height"],height+1)
                self.assertTrue(panel.get_by_role("slider").evaluate("""el=>{
                    const r=el.getBoundingClientRect();
                    return document.elementFromPoint(r.x+8,r.y+r.height/2)===el;
                }"""))
                p.locator(".viz-tweak-preview").tap()
                self.assertEqual(p.locator("path[data-series]").evaluate("e=>e.style.strokeWidth"),"2")
                p.keyboard.press("Escape")
                p.locator(".viz-tweak-reset").tap()
                panel.locator(".viz-tweak-close").tap()
                self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                self.assertFalse(panel.is_visible())
                if width == 320:
                    self.assertIsNone(p.evaluate(TWEAK_VIEW))
                    p.add_style_tag(content=".viz-tweaks-panel {height:95vh!important;max-height:none!important}")
                    self.assertIn("obscure artwork",p.evaluate(TWEAK_VIEW))
                    self.assertFalse(panel.is_visible())

    def test_tweak_follows_component_on_touch_keyboard_and_resize(self):
        from check_page import TWEAK_VIEW
        p = self.app("""<section id="one"><div data-tweak-target style="height:190px">One</div></section>
          <div style="height:230px"></div>
          <section id="two"><div data-tweak-target style="height:190px">Two</div></section>
          <script>
            const style={size:20,large:false},one=UI.id('one'),two=UI.id('two');
            new Tweak({container:one,onChange:()=>one.style.fontSize=style.size+'px'})
              .addSlider(style,'size',{label:'Size',min:14,max:28});
            new Tweak({container:two,onChange:()=>two.style.fontSize=style.large?'28px':'20px'})
              .addToggle(style,'large',{label:'Enlarge second'});
          </script>""")
        def visible(name):
            p.wait_for_function("""id=>{
              const rect=document.querySelector(id+' [data-tweak-target]').getBoundingClientRect();
              const tray=document.querySelector('.viz-tweaks-panel').getBoundingClientRect();
              return rect.top>=-1 && rect.bottom<=tray.top+1;
            }""",arg=name,timeout=900)
        p.set_viewport_size(dict(width=320,height=568))
        self.assertIsNone(p.evaluate(TWEAK_VIEW))
        self.assertEqual(p.evaluate("scrollY"),0)
        p.locator(".viz-tweaks-toggle").tap()
        visible("#one")
        second=p.get_by_role("switch",name="Enlarge second")
        second.tap()
        self.assertEqual(p.locator("#two").evaluate("e=>getComputedStyle(e).fontSize"),"28px")
        visible("#two")
        p.set_viewport_size(dict(width=375,height=610))
        p.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        visible("#two")
        p.get_by_role("slider").focus()
        p.keyboard.press("ArrowRight")
        visible("#one")
        self.assertEqual(p.get_by_role("slider").input_value(),"21")
        p.keyboard.press("Tab")
        self.assertTrue(second.evaluate("el=>el===document.activeElement"))
        visible("#two")
        p.keyboard.press("Escape")
        p.evaluate("scrollTo(0,0);document.querySelector('#two div').scrollIntoView=()=>{}")
        self.assertIn("two",p.evaluate(TWEAK_VIEW))
        self.assertFalse(p.locator(".viz-tweaks-panel").is_visible())

    def test_tweak_probe_compares_rendered_component_and_canvas(self):
        from check_page import PROBE
        p = self.app("""<style>#card::after{content:'!';color:var(--ink,black)}</style>
          <div id="card">Preview<span hidden></span></div><canvas id="swatch" width="128" height="42"></canvas>
          <output id="outside"></output>
          <script type="module">
            const state={meta:false,hidden:false,ink:false,paint:false};
            const card=UI.id('card'),canvas=UI.id('swatch'),ctx=canvas.getContext('2d');
            function draw(){
              card.dataset.meta=state.meta;
              card.style.setProperty('--unused',state.meta?'red':'blue');
              UI.id('outside').textContent=String(state.meta);
              card.firstElementChild.textContent=String(state.hidden);
              card.style.setProperty('--ink',state.ink?'red':'black');
            }
            function paint(){
              ctx.fillStyle=state.paint?'red':'blue';
              ctx.fillRect(0,0,128,42);
            }
            draw();paint();
            new Tweak({container:card,onChange:draw})
              .addToggle(state,'meta',{label:'Metadata'}).addToggle(state,'hidden',{label:'Invisible'})
              .addToggle(state,'ink',{label:'Ink'});
            new Tweak({container:canvas,onChange:paint}).addToggle(state,'paint',{label:'Paint'});
          </script>""",800)
        before=p.locator("#swatch").screenshot()
        checks=p.evaluate(PROBE)
        warnings=[x["summary"] for x in checks if x.get("review")]
        self.assertTrue(any("Metadata" in w for w in warnings),checks)
        self.assertTrue(any("Invisible" in w for w in warnings),checks)
        self.assertFalse(any("Paint" in w or "Ink" in w for w in warnings),checks)
        self.assertTrue(any("2/4 edits" in x["summary"] for x in checks),checks)
        result=next(x for x in checks if x.get("type")=="tweak")
        self.assertFalse(result["changed"],result)
        self.assertEqual((result["verified"],result["tested"]),(2,4))
        self.assertEqual(p.locator("#swatch").screenshot(),before)
        self.assertEqual(p.locator("#card").get_attribute("data-meta"),"false")

    def test_tweak_probe_ignores_svg_roundoff_but_checks_restore(self):
        from check_page import PROBE
        p = self.app("""<svg id="art" width="160" height="80">
            <circle id="dot" cx="20" cy="24" r="9"/></svg>
          <script>
            const state={move:false,broken:false},dot=UI.id('dot');
            new Tweak({container:UI.id('art'),onChange(){
              dot.setAttribute('cy',state.move?'55':'24.00002');
              if(state.broken)dot.setAttribute('fill','red');
            }}).addToggle(state,'move',{label:'Move'}).addToggle(state,'broken',{label:'Broken'});
          </script>""",360)
        checks=p.evaluate(PROBE)
        warnings=[x["summary"] for x in checks if x.get("review")]
        self.assertFalse(any("Move" in w for w in warnings),checks)
        self.assertTrue(any("Broken" in w and "return" in w for w in warnings),checks)
        self.assertTrue(any("1/2 edits" in x["summary"] for x in checks),checks)

    def test_conditional_tweak_explains_availability_and_keeps_edits(self):
        from check_page import PROBE
        p = self.app("""<button id="article" aria-pressed="false">Mark as read</button>
          <script>
            const article=UI.id('article'),state={strike:true};
            const read=()=>article.getAttribute('aria-pressed')==='true';
            function draw(){article.style.textDecoration=read()&&state.strike?'line-through':'none'}
            article.onclick=()=>{article.setAttribute('aria-pressed',String(!read()));draw()};
            const design=new Tweak({container:article,onChange:draw})
              .addToggle(state,'strike',{label:'Strike',when:read,hint:'Mark an article as read first'});
          </script>""",800)
        panel=p.locator(".viz-tweaks-panel")
        toggle=p.locator(".viz-tweaks-toggle")
        item=p.locator("#article")
        switch=panel.get_by_role("switch",name="Strike")
        hint=panel.get_by_text("Mark an article as read first")
        toggle.click()
        self.assertTrue(switch.is_disabled())
        self.assertTrue(hint.is_visible())
        self.assertIn(hint.get_attribute("id"),switch.get_attribute("aria-describedby"))
        toggle.click()
        checks=p.evaluate(PROBE)
        self.assertTrue(any("Strike" in x["summary"] and "skipped" in x["summary"] for x in checks),checks)
        self.assertEqual(next(x for x in checks if x.get("type")=="tweak")["tested"],0)
        self.assertEqual(item.get_attribute("aria-pressed"),"false")
        toggle.click()
        item.click()
        hint.wait_for(state="hidden")
        self.assertTrue(switch.is_enabled())
        self.assertTrue(switch.is_checked())
        switch.click()
        item.click()
        hint.wait_for()
        self.assertTrue(switch.is_disabled())
        self.assertFalse(switch.is_checked())
        p.evaluate("article.setAttribute('aria-pressed','true');draw();design.refresh()")
        self.assertTrue(switch.is_enabled())
        self.assertFalse(switch.is_checked())
        panel.locator(".viz-tweak-reset").click()
        self.assertEqual(item.evaluate("el=>getComputedStyle(el).textDecorationLine"),"line-through")
        toggle.click()
        checks=p.evaluate(PROBE)
        self.assertFalse(any(x.get("failure") or x.get("review") for x in checks),checks)
        self.assertTrue(any("1/1 edits" in x["summary"] for x in checks),checks)
        result=next(x for x in checks if x.get("type")=="tweak")
        self.assertTrue(result["changed"])
        self.assertEqual((result["verified"],result["tested"]),(1,1))

    def test_conditional_slider_tracks_other_controls_and_form_changes(self):
        p = self.app("""<label><input type="checkbox" id="source">Use data</label>
          <section id="panel">Sample</section><script>
            const settings={shown:false,width:4};
            new Tweak({container:UI.id('panel')})
              .addToggle(settings,'shown',{label:'Visible'})
              .addSlider(settings,'width',{label:'Width',min:1,max:8,
                when:()=>settings.shown&&UI.id('source').checked,hint:'Select data and show the line'});
          </script>""",1024)
        p.locator(".viz-tweaks-toggle").click()
        row=p.locator(".viz-tweak-range")
        note=row.locator(".viz-tweak-condition")
        inputs=row.locator("input,button")
        def disabled():
            note.wait_for(state="visible")
            self.assertEqual(inputs.count(),4)
            self.assertTrue(inputs.evaluate_all("(els,id)=>els.every(el=>el.disabled&&el.getAttribute('aria-describedby')===id)",
                                                 note.get_attribute("id")))
        disabled()
        p.get_by_role("switch",name="Visible").click()
        disabled()
        p.locator("#source").check()
        note.wait_for(state="hidden")
        number=row.get_by_role("spinbutton")
        self.assertEqual(number.get_attribute("aria-describedby"),row.locator(".viz-tweak-error").get_attribute("id"))
        number.fill("7")
        p.locator("#source").uncheck()
        disabled()
        p.locator("#source").check()
        note.wait_for(state="hidden")
        self.assertEqual(number.input_value(),"7")
        p.locator(".viz-tweak-reset").click()
        disabled()
        self.assertEqual(number.input_value(),"4")

    def test_tweak_probe_checks_render_and_restores_each_variant(self):
        from check_page import PROBE
        p = self.app("""<div class="viz-carousel">
          <section data-variant="Original">Original</section>
          <section data-variant="Test" hidden><span id="design">4</span></section>
          </div><script>
          const state={size:4,grid:true};
          const el=UI.id('design');
          new Tweak({container:el,onChange(){el.textContent=String(state.size)}})
            .addSlider(state,'size',{min:0,max:8,label:'Size'})
            .addToggle(state,'grid',{label:'Show grid'});
          </script>""",800)
        checks = p.evaluate(PROBE)
        self.assertTrue(any(x.get('review') and 'Show grid' in x['summary'] for x in checks),checks)
        self.assertFalse(any(x.get('review') and 'Size' in x['summary'] for x in checks),checks)
        self.assertTrue(any(x.get('type')=='tweak' and '1/2 edits' in x['summary'] for x in checks),checks)
        self.assertEqual(p.evaluate('[state.size,state.grid]'),[4,True])
        self.assertEqual(p.locator('#design').text_content(),'4')
        self.assertEqual(p.locator('.viz-carousel').get_attribute('data-active-variant'),'Original')
        self.assertTrue(p.locator('.viz-tweaks-panel').is_hidden())

    def test_tweak_probe_catches_redraw_losing_date(self):
        from check_page import PROBE
        p = self.app("""<section id="custom"><div id="chart"></div></section>
          <script type="module">
            const style={color:'#225588'}, chart=UI.id('chart');
            let line;
            const draw=()=>{
              line?.dispose();
              chart.replaceChildren();
              line=Viz.line({labels:['2026-12-24','2026-12-25'],index:0,
                series:[{name:'Load',color:style.color,data:[2,5]}]},chart);
            };
            draw();
            new Tweak({container:UI.id('custom'),onChange:draw})
              .addColorPicker(style,'color',{label:'Stroke'});
          </script>""",360)
        checks = p.evaluate(PROBE)
        self.assertTrue(any(x.get("failure") and "Stroke" in x["summary"] and "date" in x["summary"]
                            for x in checks),checks)
        self.assertEqual(p.locator(".vf-line-date").input_value(),"2026-12-24")

    def test_tweak_reload_is_opt_in_per_tab_and_validates_settings(self):
        import render
        fragment = """<div class="viz-carousel">
          <section data-variant="A">4</section><section data-variant="B" hidden>4</section>
        </div><script type="module">
          for(const el of document.querySelectorAll('[data-variant]')){
            const s={size:4,show:true};
            new Tweak({container:el,onChange(){el.textContent=s.show?s.size:'off'}})
              .addSlider(s,'size',{min:0,max:10,label:'Size'}).addToggle(s,'show',{label:'Show'});
          }
        </script>"""
        p = self.browser.new_page(viewport=dict(width=320,height=568),has_touch=True,service_workers="block")
        self.addCleanup(p.context.close)
        p.set_default_timeout(3000)
        errors = []
        p.on("pageerror",lambda e:errors.append(str(e)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "view.html"
            path.write_text(render.render(fragment,"Draft","en"),encoding="utf-8")
            p.goto(path.as_uri())
            toggle = p.locator(".viz-tweaks-toggle")
            keep = p.get_by_role("button",name="Keep in tab")
            note = p.locator(".viz-tweaks-note")
            size = p.get_by_role("spinbutton")
            values = p.locator("section[data-variant]")
            toggle.tap()
            note.fill("private")
            size.fill("6")
            self.assertEqual(p.evaluate("sessionStorage.length"),0)
            p.reload()
            toggle.tap()
            self.assertEqual([size.input_value(),note.input_value()],["4",""])
            size.fill("7")
            keep.tap()
            note.fill("remember me")
            p.locator(".viz-carousel-next").tap()
            p.get_by_role("switch",name="Show").tap()
            p.locator(".viz-tweak-preview").tap()
            p.reload()
            self.assertEqual(values.all_text_contents(),["7","off"])
            self.assertFalse(p.evaluate("JSON.stringify(localStorage).includes('remember me')"))
            toggle.tap()
            self.assertEqual(keep.get_attribute("aria-pressed"),"true")
            self.assertEqual(note.input_value(),"remember me")
            p.locator(".viz-tweak-reset").tap()
            p.reload()
            self.assertEqual(values.all_text_contents(),["4","off"])
            toggle.tap()
            keep.tap()
            self.assertEqual(p.evaluate("sessionStorage.length"),0)
            self.assertEqual(note.input_value(),"remember me")
            p.reload()
            self.assertEqual(values.all_text_contents(),["4","4"])
            toggle.tap()
            size.fill("9")
            keep.tap()
            path.write_text(render.render(fragment.replace("max:10","max:6"),"Draft","en"),encoding="utf-8")
            p.reload()
            self.assertEqual(values.all_text_contents(),["4","4"])
            toggle.tap()
            self.assertEqual(keep.get_attribute("aria-pressed"),"false")
            self.assertFalse(errors)

    def test_tweak_inputs_do_not_retrigger_app_controls(self):
        p = self.app("""<div id="art">4</div><input id="data" type="range">
            <script>
              window.changes=[];
              UI.live(target=>{if(target)changes.push(target.id)});
              const s={size:4},el=UI.id('art');
              new Tweak({container:el,onChange(){el.textContent=s.size}})
                .addSlider(s,'size',{label:'Size',min:0,max:8});
            </script>""",800)
        p.locator(".viz-tweaks-toggle").click()
        p.get_by_role("spinbutton").fill("7")
        p.locator(".viz-tweaks-note").fill("note")
        p.locator("#data").press("ArrowRight")
        self.assertEqual(p.locator("#art").inner_text(),"7")
        self.assertEqual(p.evaluate("changes"),["data"])

    def test_tweak_layout_and_export(self):
        from export_png import page_png
        p = self.tweak_page("carousel",1024)
        p.set_viewport_size(dict(width=1024,height=470))
        before = page_png(p,1024,1,[])
        p.locator(".viz-tweaks-toggle").click()
        ui = p.locator(".viz-tweaks-panel")
        self.assertTrue(ui.evaluate("""el=>{
          const scroll=el.querySelector('.viz-tweaks-scroll'),rect=scroll.getBoundingClientRect();
          const action=el.querySelector('.viz-tweaks-note').getBoundingClientRect();
          return scroll.scrollHeight>scroll.clientHeight && rect.bottom<=action.top &&
            document.elementFromPoint(action.left+5,action.top+5).tagName==='TEXTAREA' &&
            el.getBoundingClientRect().left>=document.querySelector('.viz-carousel').getBoundingClientRect().right;
        }"""))
        self.assertEqual(before,page_png(p,1024,1,[]))
        self.assertTrue(ui.is_visible())
        ui.get_by_role("spinbutton").fill("10")
        self.assertNotEqual(before,page_png(p,1024,1,[]))
        self.assertEqual(ui.get_by_role("spinbutton").input_value(),"10")
        p.emulate_media(media="print")
        self.assertTrue(ui.is_hidden())
        p.emulate_media(media="screen")
        self.assertTrue(ui.is_visible())

    def test_tweak_with_ui_helper_in_plain_fragment(self):
        import render
        html = """<figure id="preview">Normal</figure>
          <script type="module">
          const { id } = UI;
          const container = id("preview"), state = {dense:false};
          const onChange = () => container.textContent = state.dense ? 'Tight' : 'Normal';
          new Tweak({container, onChange}).addToggle(state, 'dense', {label:'Compact'});
          </script>"""
        p = self.open_page(render.render(html, "Design", "en"), "design")
        p.locator(".viz-tweaks-toggle").tap()
        p.get_by_role("switch", name="Compact").tap()
        self.assertEqual(p.locator("#preview").inner_text(), "Tight")
        p.locator(".viz-tweak-reset").tap()
        self.assertEqual(p.locator("#preview").inner_text(), "Normal")

    def test_tweak_shared_only_switch_and_long_page_snapshot(self):
        from export_png import page_png
        p = self.app("""<div class="viz-carousel" aria-label="Options">
          <section data-variant="A">First option</section><section data-variant="B">Second</section>
          </div><div id="common" aria-label="Common"></div><div style="height:1250px">More</div>
          <script>
          const settings = {dense:false};
          const common = document.getElementById('common');
          const draw = () => common.textContent = settings.dense ? 'Tight' : 'Normal';
          draw();
          new Tweak({container:common,onChange:draw}).addToggle(settings,'dense',{label:'Compact'});
          </script>""",1080)
        p.locator(".viz-tweaks-toggle").click()
        p.get_by_role("switch",name="Compact").click()
        p.locator(".viz-tweak-preview").click()
        self.assertEqual(p.locator("#common").inner_text(),"Normal")
        p.locator(".viz-carousel-next").click()
        self.assertEqual(p.locator("#common").inner_text(),"Tight")
        self.assertEqual(p.locator(".viz-tweak-preview").get_attribute("aria-pressed"),"false")
        p.locator(".viz-tweak-close").click()
        normal = page_png(p,1080,1,[])
        p.locator(".viz-tweaks-toggle").click()
        p.locator(".viz-tweaks-note").fill("This note is private")
        p.locator(".viz-tweak-feedback").click()
        self.assertEqual(p.locator(".viz-draft button").count(),2)
        self.assertTrue(normal == page_png(p,1080,1,[]),"Design feedback leaked into the PNG")
        self.assertIn("This note is private",p.locator(".viz-draft textarea").input_value())
        self.assertTrue(p.locator(".viz-draft").is_visible())

    def test_live_range_and_reset(self):
        form = """<form class="panel">
        <div class="row">
        <label for="r">Level <span data-for="r" data-digits="2"></span>
        <input type="range" id="r" min="0" max="10" step=".1" value="2"></label>
        <label>Mode <select><option>SomethingLongEnoughToWrapEvenOnNarrowScreens</option></select></label>
        </div><button type="reset">Reset</button>
        <output for="r"></output> <b id="value"></b></form>
        <script>UI.live(()=>UI.id("value").textContent = UI.id("r").valueAsNumber * 4)</script>"""
        for w, theme in ((320, "dark"), (980, "light")):
            p = self.app(form, w, theme)
            values = lambda: p.locator("form span,form output,form b").all_text_contents()
            self.assertEqual(values(), ["2.00","2","8"])
            p.locator("#r").press("ArrowRight")
            self.assertEqual(values(), ["2.10","2.1","8.4"])
            p.locator("form button").click()
            p.wait_for_function("document.querySelector('output').textContent === '2'")
            self.assertEqual(values(), ["2.00","2","8"])
            self.assertEqual(p.evaluate("""() => {
                const [a,b]=document.querySelectorAll("label");
                return b.offsetTop>=a.offsetTop+a.offsetHeight;
            }"""), w == 320)
            if w == 320:
                self.assertGreaterEqual(p.locator("form button").bounding_box()["height"],44)

    def test_touch_mark_and_button_geometry(self):
        pg = self.app("""<style>.mark{position:absolute;height:34px;padding:0;left:10px;width:115px}
        .row2{top:40px}</style><section style="position:relative;height:100px">
        <button class="mark" style="top:0">First</button><button class="mark row2">Next</button>
        <button hidden class="mark" style="top:0">Closed</button></section><button id="ordinary">Open</button>""")
        self.assertGreaterEqual(pg.locator("#ordinary").bounding_box()["height"], 44)
        self.assertEqual(pg.locator(".mark").first.bounding_box()["height"],34)
        self.assertFalse(pg.evaluate(self.metrics)["controlHits"])
        pg.locator(".row2").evaluate("e=>e.style.top='30px'")
        self.assertEqual(pg.evaluate(self.metrics)["controlHits"],[["First","Next","115×4px"]])
        pg.locator(".row2").evaluate("e=>e.style.top='33px'")
        self.assertFalse(pg.evaluate(self.metrics)["controlHits"])

    def test_app_drag_hit_capture_and_release(self):
        p = self.app("""<canvas width="480" height="240" id="area"
            style="width:260px;padding:8px;border:2px solid"></canvas>
            <script>window.points=[]
            UI.drag(UI.id('area'),(x,y)=>points.push([x,y]),(x,y)=>x<50)</script>""")
        box = p.locator("canvas").bounding_box()
        mouse = p.mouse
        def move(x, y):
            mouse.move(box["x"]+10+x/2,box["y"]+10+y/2)
        move(150,20)
        mouse.down()
        move(65,75)
        mouse.up()
        self.assertEqual(p.evaluate("points"),[])
        move(30,20)
        mouse.down()
        move(150,70)
        move(520,180)
        mouse.up()
        move(80,90)
        self.assertEqual(p.evaluate("points"),[[150,70],[520,180]])
        self.assertEqual(p.locator("canvas").evaluate("e=>getComputedStyle(e).touchAction"), "none")

    def test_native_library_views(self):
        p = self.render("plot", '{title:"Plot",marks:[Plot.dot([[1,7],[2,4]])]}')
        self.assertEqual(p.locator('[aria-label="dot"] circle').count(), 2)
        self.assertTrue(p.evaluate("!!Plot.plot && !!d3.extent && !globalThis.echarts"))
        e = self.render("echarts", """{title:"Test", option:{xAxis:{type:"category",data:["A","B","C"]},
             yAxis:{type:"value"},series:[{name:"One",type:"bar",data:[2,3,4]},
             {name:"Two",type:"line",data:[5,2,3]}]}}""", theme="dark")
        self.assertTrue(e.evaluate("!!echarts.init && !globalThis.Plot && !globalThis.d3"))
        chart = 'echarts.getInstanceByDom(document.querySelector(".vz-plot"))'
        self.assertEqual(e.evaluate(chart + ".getOption().series[1].data"), [5,2,3])
        self.assertEqual(e.evaluate(chart + ".getOption().legend[0].top"), 0)
        e.set_viewport_size(dict(width=740, height=720))
        e.wait_for_function(chart + ".getWidth() > 620")
        dark = e.evaluate(chart + ".getOption().color[0]")
        e.emulate_media(color_scheme="light")
        e.wait_for_function("dark=>" + chart + ".getOption().color[0]!==dark", arg=dark)

    def test_plot_marks_and_missing_values(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "values.csv"
            def draw(data, chart, **opts):
                f.write_text(data, encoding="utf-8")
                raw = render.csv_view(f, None, "Test", False, "en", chart=chart, **opts)
                return self.open_page(render.render(raw, "Test", "en"), chart)
            pg = draw("time,v\n12:30,8\n12:10,3\n12:00,1\n12:20,\n12:40,4", "line", mark="max")
            self.assertIn("12:30", pg.locator('[aria-description="highlight"]').text_content())
            self.assertEqual(pg.locator('[aria-label="line"] path').first.get_attribute("d").count("M"), 2)
            pg = draw("x,y,group,id\n1,2,A,001\n1,9,B,002", "dot", by="group", label="id", mark="max")
            self.assertIn("002", pg.locator('[aria-description="highlight"]').text_content())
            pg = draw("group,n\nA,-3\nB,0\nC,4\nD,", "bar")
            self.assertEqual(pg.locator('[aria-description="values"] text').all_text_contents(), ["-3","0","+4","—"])
            self.assertIn("C +4", pg.evaluate(self.metrics)["vals"])
            pg = draw("group,n\nA,0\nB,0", "bar")
            widths = pg.locator('[aria-label="bar"] rect').evaluate_all('rs => rs.map(r => r.getBBox().width)')
            self.assertEqual(widths, [0, 0])  # equal-value scales must not expand zero bars
            draw("item,n\nLong item label,-32505240\nB,109607880.55\nC,0", "bar")
            draw("date,n\n2026-02-01,13219000\n2027-02-01,8700000", "line", mark="max")
            draw("label,n\nAn exceptionally long category,1\nAnother unusually long category,5", "line")
            pg = draw("group,n\nA,0\nA,10\nB,5\nB,15", "box")
            self.assertTrue(pg.locator("svg rect").count())

    def test_annotations_click_box_edit_persist_export_import(self):
        import json, render
        fragment = (
            '<h1>Annotated demo</h1><p>Adjustable layout</p>'
            '<button id="go" type="button">Apply</button>'
            '<div id="chart" style="height:220px"></div>'
            '<script>Viz.line({title:"Annotated demo",labels:["2025-01-01","2025-01-02","2025-01-03"],'
            'series:[{name:"n",data:[1,3,2]}]},"#chart")</script>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "annot.html"
            path.write_text(render.render(fragment, "Annotated demo", "en"), encoding="utf-8")
            page = self.browser.new_page(viewport=dict(width=800, height=760), accept_downloads=True,
                                         reduced_motion="reduce", color_scheme="light")
            self.addCleanup(page.context.close)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
              writeText: async text=>{window.testCopied=text}
            }})""")
            page.goto(path.as_uri())
            toggle = page.locator("[data-viz-annotate-toggle]")
            self.assertEqual(toggle.get_attribute("aria-label"), "Annotations")
            self.assertEqual(page.locator(".viz-theme-bar > button").count(),2)
            initial_box = toggle.bounding_box()
            toggle.click()
            self.assertEqual(toggle.get_attribute("aria-pressed"), "true")
            self.assertEqual(page.locator(".viz-annot-overlay").count(), 1)
            self.assertFalse(page.locator(".viz-note-panel").is_visible())
            self.assertTrue(page.locator(".viz-annot-bar").is_visible())
            page.mouse.move(120, 60)
            self.assertTrue(page.locator(".viz-annot-hover").is_visible())
            box = page.locator("#go").bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            self.assertEqual(page.locator(".viz-note-composer").is_visible(), True)
            self.assertIn("Button", page.locator(".viz-note-context").inner_text())
            self.assertIn("Apply", page.locator(".viz-note-context").inner_text())
            page.locator(".viz-note-composer textarea").fill("Make this button primary.")
            page.locator(".viz-note-composer button[type=submit]").click()
            self.assertEqual(page.locator(".viz-note-pin").count(), 1)
            self.assertEqual(page.locator("[data-viz-annot-list]").inner_text(), "List 1")
            self.assertFalse(page.locator(".viz-note-panel").is_visible())
            page.mouse.move(150, 500)
            page.mouse.down()
            page.mouse.move(320, 560, steps=5)
            page.mouse.up()
            self.assertIn("Selected area", page.locator(".viz-note-context").inner_text())
            page.locator(".viz-note-composer textarea").fill("Reduce this empty area.")
            page.locator(".viz-note-composer button[type=submit]").click()
            self.assertEqual(page.locator(".viz-note-pin").count(), 2)
            self.assertEqual(page.locator(".viz-note-box").count(), 1)
            page.locator(".viz-note-pin").first.click()
            self.assertEqual(page.locator(".viz-note-composer textarea").input_value(), "Make this button primary.")
            page.locator(".viz-note-composer textarea").fill("Make this button primary and larger.")
            page.locator(".viz-note-composer button[type=submit]").click()
            page.locator("[data-viz-annot-list]").click()
            self.assertTrue(page.locator(".viz-note-panel").is_visible())
            self.assertIn("Make this button primary and larger.", page.locator(".viz-note-item").first.inner_text())
            page.locator(".viz-note-item").nth(1).get_by_role("button", name="Delete").click()
            self.assertEqual(page.locator(".viz-note-pin").count(), 1)
            self.assertEqual(page.locator(".viz-note-box").count(), 0)
            page.get_by_role("button", name="Export").click()
            report = page.locator("dialog.viz-draft textarea").input_value()
            self.assertIn("Annotated demo", report)
            self.assertIn("Make this button primary and larger.", report)
            self.assertIn("#go", report)
            page.locator("dialog.viz-draft textarea").fill(report + "\nExtra instruction")
            page.locator("dialog.viz-draft .btn-primary").click()
            self.assertIn("Extra instruction", page.evaluate("window.testCopied"))
            page.keyboard.press("Escape")
            page.wait_for_function("!document.querySelector('dialog.viz-draft')")
            with page.expect_download() as download:
                page.get_by_role("button", name="Download JSON").click()
            downloaded = Path(download.value.path())
            payload = json.loads(downloaded.read_text())
            self.assertEqual(len(payload["annotations"]), 1)
            self.assertEqual(payload["annotations"][0]["kind"], "element")
            self.assertIn("Make this button primary and larger.", payload["annotations"][0]["note"])
            page.get_by_role("button", name="Clear all").click()
            self.assertEqual(page.locator(".viz-note-pin").count(), 0)
            page.locator("input[data-viz-note-import]").set_input_files(str(downloaded))
            page.wait_for_function("document.querySelectorAll('.viz-note-pin').length === 1")
            self.assertIn("Imported 1", page.locator(".viz-note-status").inner_text())
            self.assertIn("Make this button primary and larger.", page.locator(".viz-note-item").first.inner_text())
            page.keyboard.press("Escape")
            self.assertFalse(page.locator(".viz-note-panel").is_visible())
            self.assertEqual(page.locator(".viz-annot-overlay").count(), 0)
            self.assertEqual(toggle.get_attribute("aria-pressed"), "false")
            page.reload()
            page.wait_for_selector(".viz-note-pin")
            self.assertEqual(page.locator(".viz-note-pin").count(), 1)
            self.assertEqual(page.locator(".viz-annot-count").inner_text(), "1")
            self.assertEqual(toggle.get_attribute("title"), "Annotations (1)")
            self.assertEqual(toggle.bounding_box(), initial_box)
            page.locator(".viz-note-pin").first.click()
            self.assertTrue(page.locator(".viz-note-composer").is_visible())
            self.assertEqual(toggle.get_attribute("aria-pressed"), "false")
            page.keyboard.press("Escape")
            self.assertFalse(page.locator(".viz-note-composer").is_visible())
            self.assertEqual(errors, [])

    def test_annotation_label_targets_form_control(self):
        import render
        fragment = ('<form class="panel"><label id="filter"><span>Region</span>'
                    '<select><option>All places</option><option>North</option></select></label></form>')
        page = self.open_page(render.render(fragment, "Filter", "en"), "filter", width=360)
        page.locator("[data-viz-annotate-toggle]").tap()
        box = page.locator("#filter span").bounding_box()
        page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        context = page.locator(".viz-note-context").inner_text()
        self.assertIn("Field", context)
        self.assertIn("Region", context)
        self.assertNotIn("All places", context)
        page.locator(".viz-note-composer textarea").fill("Make this multi-select")
        page.locator(".viz-note-composer button[type=submit]").tap()
        page.locator("[data-viz-annot-list]").tap()
        page.get_by_role("button", name="Export").tap()
        report = page.locator("dialog.viz-draft textarea").input_value()
        self.assertIn("Region", report)
        self.assertIn("> select", report)
        self.assertNotIn("All places", report)

    def test_series_filters_peaks_and_readout(self):
        import render
        from check_page import PROBE
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / "test.csv"
            data.write_text("t,city,x,y\n10,A,3,12\n1,A,0,2\n2,A,5,4\n"
                            "1,B,10,1\n2,B,12,\n10,B,11,6\n", encoding="utf-8")
            raw = render.csv_view(data, ["t","city"], "Cities", False, "en", chart="series",
                                  metrics=[["x","Share","%"],["y","Flow"," L"]])
        for width, theme in [(320,"light"), (960,"dark")]:
            pg = self.open_page(render.render(raw, "Cities", "en"), "series", width, theme)
            errors = []
            pg.on("pageerror", lambda ex: errors.append(str(ex)))
            peak = pg.locator("#peak")
            self.assertIn("B · 2 · 12%", peak.inner_text())
            self.assertIn("2 of 2", pg.locator("#summary").inner_text())
            self.assertIn("+5 pp", pg.locator(".vf-delta").first.inner_text())
            # Axis is proportional to 1, 2, 10. Moving the cursor leaves the peak marked.
            geom = pg.locator("#chart svg").evaluate("""p => {
                const mark=p.querySelector('.vf-focus');
                return [(+mark.getAttribute('cx') - p.X(1))/(p.X(10)-p.X(1)),p.Y(12)-mark.cy.baseVal.value];
            }""")
            self.assertAlmostEqual(geom[0], 1/9, places=4)
            self.assertAlmostEqual(geom[1], 0, places=4)
            pg.locator("#chart select").select_option(label="10")
            self.assertIn("+3 pp", pg.locator(".vf-delta").first.inner_text())
            self.assertEqual(pg.locator("#chart .vf-point-label").text_content(), "Peak 12%")
            color = pg.locator("#chart path[data-series]").last.get_attribute("stroke")
            legend = pg.locator("#groups .vf-dot")
            marker = "e=>[getComputedStyle(e).backgroundColor,getComputedStyle(e).clipPath]"
            identity = legend.last.evaluate(marker)
            self.assertNotEqual(identity[0], legend.first.evaluate(marker)[0])
            self.assertNotEqual(identity[1], legend.first.evaluate(marker)[1])
            self.assertEqual(pg.locator("#chart .vf-focus").evaluate("e=>getComputedStyle(e).fill"), identity[0])
            self.assertEqual(pg.locator("#chart [data-reading]").get_attribute("data-reading"), "10")
            checks = pg.evaluate(PROBE)
            self.assertTrue(any(x.get("type")=="series" for x in checks),checks)
            self.assertFalse(any(x.get("failure") for x in checks),checks)
            self.assertEqual(pg.locator("#chart [data-reading]").get_attribute("data-reading"), "10")
            pg.get_by_role("tab", name="Flow").click()
            self.assertIn("A · 10 · 12 L", peak.inner_text())
            self.assertEqual(pg.locator("#chart path[data-series]").last.get_attribute("d").count("M"), 2)
            pg.get_by_role("button", name="A", exact=True).click()
            self.assertIn("B · 10 · 6 L", peak.inner_text())
            self.assertEqual(pg.locator("#chart path[data-series]").get_attribute("stroke"), color)
            self.assertEqual(pg.locator("#chart .vf-values .vf-dot").evaluate(marker), identity)
            self.assertEqual(pg.locator("#chart .vf-focus").evaluate("e=>getComputedStyle(e).fill"), identity[0])
            self.assertEqual(pg.get_by_role("button", name="B", exact=True).get_attribute("aria-disabled"), "true")
            pg.locator("#groups button").last.evaluate("b=>b.click()")
            self.assertIn("B · 10 · 6 L", peak.inner_text())
            pg.get_by_role("tab", name="Share").click()
            self.assertIn("B · 2 · 12%", peak.inner_text())
            pg.locator("details summary").click()
            self.assertEqual(pg.locator("#data-table tbody td").all_inner_texts(), ["10","12","11"])
            self.assertLessEqual(pg.evaluate("document.documentElement.scrollWidth"), width+1)
            self.assertFalse(errors)

    def test_series_keeps_picked_date_and_recomputes_peak(self):
        import render
        from check_page import PROBE
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / "week.csv"
            data.write_text("date,line,minutes,output\n"
                            "2026-12-24,A,9,3\n2026-12-24,B,4,5\n"
                            "2026-12-25,A,1,\n2026-12-25,B,2,6\n"
                            "2026-12-26,A,3,7\n2026-12-26,B,5,8\n",encoding="utf-8")
            src = render.csv_view(data, ["date","line"], "Week", False, "en", chart="series",
                                   metrics=[["minutes","Downtime","min"],["output","Output","pcs"]])
        for width in (320,1120):
            p = self.open_page(render.render(src,"Week","en"),"series",width)
            date = p.locator("#chart input[type=date]")
            self.assertEqual(date.input_value(),"2026-12-24")
            p.get_by_role("tab",name="Output").click()
            self.assertEqual(date.input_value(),"2026-12-26")
            p.get_by_role("button",name="Previous day").click()
            p.get_by_role("tab",name="Downtime").click()
            self.assertEqual(date.input_value(),"2026-12-25")
            self.assertIn("A · 2026-12-24",p.locator("#peak").inner_text())
            p.get_by_role("tab",name="Output").click()
            p.locator("#groups button").last.click()
            self.assertEqual(date.input_value(),"2026-12-25")
            self.assertIn("A · 2026-12-26",p.locator("#peak").inner_text())
            p.get_by_role("button",name="Previous day").click()
            p.locator("#groups button").last.click()
            self.assertEqual(date.input_value(),"2026-12-24")
            checks = p.evaluate(PROBE)
            self.assertFalse([x for x in checks if x.get('failure')],checks)
            self.assertTrue(any(x.get('type')=='series' for x in checks),checks)
            self.assertEqual(date.input_value(),"2026-12-24")
            self.assertEqual(p.get_by_role("tab",selected=True).inner_text(),"Output")
            self.assertEqual(p.locator('#groups button[aria-pressed=true]').count(),2)
            p.evaluate("""document.querySelector('#metric').addEventListener('change',()=>{
              const date=document.querySelector('#chart input[type=date]');
              date.value=date.max;date.dispatchEvent(new Event('change'));
            })""")
            checks = p.evaluate(PROBE)
            self.assertTrue(any(x.get('failure') and 'date' in x['summary'] for x in checks),checks)

    def test_series_conclusions_and_ties(self):
        import render, struct
        from export_png import page_png
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data.csv"
            path.write_text("month,area,rate,flow\n2026-01,A,10.1,0\n2026-02,A,11,8\n2026-03,A,12.2,1\n"
                            "2026-01,B,40.6,\n2026-02,B,41,\n2026-03,B,42.7,\n", encoding="utf-8")
            raw = render.csv_view(path, ["month","area"], "趨勢", False, "zh-TW", chart="series",
                                  metrics=[["rate","比率","%"],["flow","流量"," 公升"]])
        page = self.open_page(render.render(raw, "Test"), "series", 800)
        summary = page.locator("#summary")
        self.assertIn("逐月上升", summary.inner_text())
        self.assertIn("A、B", summary.inner_text())
        self.assertIn("2.1 個百分點", summary.inner_text())
        self.assertEqual(page.locator("#data-table th").first.text_content(), "月份")
        self.assertEqual(page.locator("#chart text[aria-label]").all_text_contents(), ["1 月", "2 月", "3 月"])
        self.assertGreaterEqual(page.locator("#chart .vf-axis").first.evaluate(
            "e=>parseFloat(getComputedStyle(e).fontSize)"), 13)
        self.assertGreater(page.locator(".vf-line-info").bounding_box()["y"],
                           page.locator("#chart svg").bounding_box()["y"])
        # The exported page keeps the plot and readout, without leaving the live page in snapshot mode.
        image = page_png(page, 800, 1, [])
        width, height = struct.unpack(">II", image[16:24])
        self.assertEqual(width, 800)
        self.assertLess(height, 600)
        self.assertGreater(page.locator("#chart svg").bounding_box()["height"], 260)
        self.assertTrue(page.locator("details summary").is_visible())
        self.assertTrue(page.locator("[data-viz-theme-bar]").is_visible())
        self.assertIsNone(page.locator("html").get_attribute("data-viz-snapshot"))
        page.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertEqual(page.locator("#metric button:visible").all_text_contents(), ["比率"])
        self.assertFalse(page.locator("#chart select").is_visible())
        self.assertEqual(page.locator("[data-reading]").evaluate(
            "e=>getComputedStyle(e,'::after').content"), '"2026-03"')
        self.assertFalse(page.locator("details summary").is_visible())
        page.evaluate("document.documentElement.removeAttribute('data-viz-snapshot')")
        page.get_by_role("tab", name="流量").click()
        self.assertNotIn("逐月上升", summary.inner_text())
        self.assertIn("A · 2026-02", page.locator("#peak").inner_text())
        page.get_by_role("button", name="A", exact=True).click()
        self.assertIn("沒有可顯示", summary.inner_text())
        self.assertEqual(page.locator("#chart .vf-focus").count(), 0)
        page.get_by_role("tab", name="比率").click()
        self.assertIn("B", summary.inner_text())
        self.assertNotIn("A", summary.inner_text())
        self.assertEqual(page.locator("#chart .vf-focus").count(), 1)

    def test_line_date_picker_steps_and_snaps(self):
        cfg = {"title": "Daily", "labels": ["2025-01-01", "2025-01-03", "2025-01-06"],
               "series": [{"name": "n", "data": [1, 5, 3]}]}
        page = self.render("line", cfg, width=360)
        self.assertEqual(page.locator(".vf-line-info select").count(), 0)
        field = page.locator("input.vf-line-date")
        self.assertEqual(field.get_attribute("min"), "2025-01-01")
        self.assertEqual(field.get_attribute("max"), "2025-01-06")
        self.assertEqual(field.input_value(), "2025-01-06")
        steps = page.locator(".vf-date-step")
        self.assertTrue(steps.nth(1).is_disabled())
        self.assertIn("3", page.locator(".vf-line-info dd").first.inner_text())
        steps.nth(0).tap()
        self.assertEqual(field.input_value(), "2025-01-03")
        self.assertIn("5", page.locator(".vf-line-info dd").first.inner_text())
        self.assertFalse(steps.nth(1).is_disabled())
        steps.nth(0).tap()
        self.assertEqual(field.input_value(), "2025-01-01")
        self.assertTrue(steps.nth(0).is_disabled())
        page.evaluate("""()=>{
          const el=document.querySelector('.vf-line-date')
          el.value='2025-01-05';el.dispatchEvent(new Event('change',{bubbles:true}))
        }""")
        self.assertEqual(field.input_value(), "2025-01-06")
        self.assertIn("3", page.locator(".vf-line-info dd").first.inner_text())
        categorical = self.render("line", {"labels": ["Alpha", "Beta"], "series": [{"name": "n", "data": [1, 2]}]})
        self.assertEqual(categorical.locator(".vf-line-info select").count(), 1)

    def test_change_and_pooled_rates_across_widths(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "counts.csv"
            f.write_text("t,v\n2024-03-01,24\n2024-02-28,23\n2024-02-29,50.3\n2024-03-02,22", encoding="utf-8")
            raw = render.csv_view(f, None, "Daily", False, "en", chart="line", mark="drop", unit="kg")
            f.write_text("g,p,n\nA,4,5\nA,1,15\nB,0,0\nC,0,4\nD,1,1", encoding="utf-8")
            rate = render.csv_view(f, None, "Rates", False, "en", rates=True, sort="desc")
        for w in (320,800):
            p = self.open_page(render.render(raw,"Daily","en"), "change", width=w)
            label = p.locator('[aria-description="highlight"] text')
            self.assertIn("2024-03-01",label.text_content())
            self.assertIn("26.3 kg",label.text_content())
            self.assertIn("x: 02-28 … 03-02",p.evaluate(self.metrics)["vals"])
            self.assertEqual(p.locator('[aria-label="x-axis tick label"] text').all_text_contents(),
                             ["02-28","02-29","03-01","03-02"])
            dots = p.locator('[aria-label="dot"] circle').evaluate_all(
                'els=>els.map(e=>{const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})')
            self.assertEqual(len(dots), 5)
            self.assertAlmostEqual(dots[2][0],dots[4][0],delta=.1)
            self.assertAlmostEqual(dots[2][1],dots[4][1],delta=.1)
            self.assertLess(label.bounding_box()["y"]+label.bounding_box()["height"],min(d[1] for d in dots))
            p = self.open_page(render.render(rate,"Rates","en"), "rates", width=w)
            widths = p.locator('[aria-label="bar"] rect').evaluate_all('rs=>rs.map(r=>r.getBBox().width)')
            self.assertEqual(len(widths),3)
            self.assertAlmostEqual(widths[0]/4, widths[1],delta=.1)
            self.assertEqual(widths[2],0)
            summary = p.evaluate(self.metrics)["vals"]
            self.assertIn("5 / 20",summary)
            self.assertIn("25.0%",summary)
            self.assertIn("0 / 0",summary)

    def test_complete_bar_names_and_all_extremes(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"v.csv"
            f.write_text("group,amount\nEast distribution hub (north),-3\nEast distribution hub (south),-3\nDepot,2\nCity,0\nOther,\n",encoding="utf-8")
            raw=render.csv_view(f,None,"Revenue",False,"en",chart="bar",mark="min",sort="asc")
            with self.assertRaises(ValueError):
                render.csv_view(f,None,"Revenue",False,"en",chart="bar",mark="last")
        for w in (320,860):
            page=self.open_page(render.render(raw,"Revenue","en"),"min",w)
            self.assertEqual(page.locator(".vz-focus").all_text_contents(), ["-3","-3"])
            self.assertIn("(north)",page.locator(".vz-plot").text_content())
            self.assertIn("(south)",page.locator(".vz-plot").text_content())
            self.assertIn("Other —",page.evaluate(self.metrics)["vals"])
            self.assertNotIn("…",page.locator(".vz-plot").text_content())
            bounds=page.locator('[aria-label="bar"] rect').evaluate_all(
                "es=>es.map(e=>{const r=e.getBoundingClientRect();return [r.left,r.width]})")
            self.assertEqual(len(bounds),4)
            self.assertAlmostEqual(bounds[0][0]+bounds[0][1],bounds[3][0],delta=.1)
            self.assertAlmostEqual(bounds[0][1]*2,bounds[3][1]*3,delta=.1)
            self.assertEqual(bounds[2][1],0)

    def test_small_daily_chart_preserves_dates_and_marks_missing(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"daily.csv"
            f.write_text("date,n\n2024-03-05,7\n2024-02-25,2\n2024-02-26,0\n2024-02-28,3\n2024-02-29,\n2024-03-01,5\n2024-03-02,4\n2024-03-03,2\n2024-03-04,0", encoding="utf-8")
            fragment = render.csv_view(f, None, "Daily", False, "zh-TW", chart="line", mark="max", every="day")
        for w,theme in [(320,"light"),(360,"dark"),(800,"light")]:
            page = self.open_page(render.render(fragment,"Chart","zh-TW"),"line",w,theme)
            axis = page.locator('[aria-label="x-axis tick label"] text')
            self.assertEqual(axis.count(),10)
            gaps = page.locator('[aria-description="missing"] text')
            self.assertEqual(gaps.all_text_contents(),["缺測","缺測"])
            self.assertEqual(page.locator('[aria-label="line"] path').first.get_attribute("d").count("M"),3)
            self.assertEqual(page.locator('[aria-label="dot"]').first.locator("circle").count(),8)
            self.assertTrue(axis.evaluate_all("""els=>els.every((e,i)=>!i||
               e.getBoundingClientRect().left>=els[i-1].getBoundingClientRect().right-1)"""))

    def test_shared_legend_symbols_and_full_wrapped_labels(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"y.csv"
            f.write_text("t,A,B\nWeekend opening,1,4\nWeekday closing,3,6\n",encoding="utf-8")
            raw=render.csv_view(f,None,"Daily",False,"en",chart="line")
        page=self.open_page(render.render(raw,"Chart","en"),"line",320)
        self.assertEqual(page.locator(".vz-plot figure > div > span").all_text_contents(),["A","B"])
        self.assertEqual(len(set(page.locator(".vz-plot figure > div svg path").evaluate_all(
            "es=>es.map(e=>e.getAttribute('d'))"))),2)
        self.assertNotIn("…",page.locator(".vz-plot").text_content())
        self.assertEqual(page.locator('[aria-label="line"] path').count(),2)

    def test_initial_and_selected_net_change(self):
        import render, json
        for a, delta, want, theme in ((5, 4, "+4", "light"), (2, -5, "−5", "dark"), (-2, 0, "0", "light")):
            data = dict(start=a,changes=[["A",3],["B",delta-3]],unit=" t",takeaway="old")
            title = "Result <b> & </script>."
            src = render.figure_source("bridge",json.dumps(data),summary=title,source="Annual")
            pg = self.open_page(render.render(src,"chart","en"),"bridge",320,theme)
            self.assertEqual(pg.locator(".vf-summary").text_content(), title)
            initial = pg.evaluate(self.metrics)["vals"]
            self.assertIn(title,initial)
            self.assertIn("Net change "+want+" t",initial)
            self.assertEqual(pg.locator(".vf-intro p").all_text_contents(),[title,"Annual"])
            for i in (0,2,3):
                pg.locator(".vf-slice").nth(i).tap()
                self.assertEqual(pg.locator(".vf-bridge-net").inner_text(), "Net change "+want+" t")
            self.assertIn("Net change",pg.locator(".vf-bridge-detail").inner_text())
            self.assertLessEqual(pg.evaluate(self.metrics)["width"],321)
        pg = self.render("bridge",dict(start=7,changes=[["X",1]],title="Eight",takeaway=" Eight "))
        self.assertEqual(pg.locator(".vf-summary").count(),0)

    def test_narrow_svg_neighbours(self):
        pg = self.open_page("""<svg width="260" height="90" style="font:14px sans-serif">
            <text x="10" y="30">Alpha</text><text x="130" y="30">Beta</text></svg>""", "neighbours")
        for overlap, expected in ((2.5, [["Alpha","Beta"]]), (-1, []), (0, []), (1, [])):
            pg.evaluate("""overlap=>{
               const [a,b]=document.querySelectorAll('text');
               b.setAttribute("x", a.getBBox().x + a.getBBox().width - overlap);
            }""", overlap)
            self.assertEqual(pg.evaluate(self.metrics)["hits"],expected)

    def test_js_error_locations(self):
        import render
        from check_page import LOCATIONS, error_lines
        with tempfile.TemporaryDirectory() as d:
            pg = self.browser.new_page()
            self.addCleanup(pg.context.close)
            pg.add_init_script(LOCATIONS)
            path = Path(d) / "check page.html"
            for wrapped in (True, False):
                for body in ("let x = ;", "throw Error('oops')", "let x=1"):
                    fragment = "<h2>Test</h2>\n<script>\n"+body+"\n</script>"
                    page = render.render(fragment, "Example", "en") if wrapped else fragment
                    path.write_text(page, encoding="utf-8")
                    pg.goto(path.as_uri())
                    result = error_lines(pg,path)
                    if body == "let x=1":
                        self.assertEqual(result,[])
                    else:
                        self.assertEqual(len(result),1)
                        self.assertIn("check page.html:"+str(page.splitlines().index(body)+1)+":", result[0])
                        self.assertEqual("fragment:3:" in result[0],wrapped)

    def test_local_assertion_and_layout_checks(self):
        from check_page import exercise
        from playwright.sync_api import Error
        page=self.open_page("""<main><form><button id="a" type="button" onclick="b.value++">Next</button>
            <output id="b">2</output></form></main>""","controls",width=360)
        self.assertEqual(exercise(page,"async()=>{a.click(); return {next:b.value==='3'}}"),["next"])
        for js in ["()=>false","()=>{}", "()=>({wrong:false})", "()=>({invalid:1})", "()=>{throw Error('bad')}"]:
            with self.assertRaises(Error):
                exercise(page,js)
        page.evaluate("()=>{a.style='width:12px; white-space:nowrap; overflow:hidden'}")
        self.assertTrue(page.evaluate(self.metrics)["cut"])

    def dashboard(self, width=800, theme="light", csv=None):
        import render
        raw = (render.ROOT/"templates"/"dashboard.html").read_text(encoding="utf-8")
        if csv:
            head, sep, rest = raw.partition('<script id="viz-data" type="text/plain">')
            raw = head + sep + csv + "</script>" + rest.split("</script>", 1)[1]
        pg = self.open_page(render.render(raw, "Dashboard", "zh-CN"), "dashboard", width, theme)
        pg.wait_for_function("document.querySelectorAll('[_echarts_instance_]').length === 4")
        return pg

    def test_dashboard_snapshot_and_interactions(self):
        import struct
        from export_png import page_png
        pg = self.dashboard()
        self.assertEqual(pg.locator(".dash-metric-spark").count(), 4)
        self.assertTrue(pg.evaluate("""() => {
            const net = document.querySelector('#kpi-net').config.trendValues;
            const rows = document.querySelector('#records').config.rows;
            const last = rows.filter(r=>r.date===rows[0].date).reduce((s,r)=>s+r.net,0);
            return net.length===30 && Math.abs(net.at(-1)-last)<1e-6;
        }"""))
        self.assertEqual(pg.locator("#records th.text-end").count(), 4)
        self.assertLess(struct.unpack(">II", page_png(pg,800,1,[])[16:24])[1], 1300)
        pg.locator('[data-preset="14"]').click()
        pg.locator("#scope select[data-filter=channel]").select_option("门店")
        pg.locator("#trend-breakdown").select_option("region")
        pg.locator("#trend-metric button").first.press("ArrowRight")
        self.assertEqual(pg.locator("#trend-metric [aria-selected=true]").inner_text(), "订单")
        pg.wait_for_function("""() => {
            const bars = echarts.getInstanceByDom(document.querySelector('#compare-chart')).getOption().series;
            return bars.length===1 && bars[0].itemStyle.color===VizCharts.tokens().series[1];
        }""")
        key = pg.locator("#trend-key button").first
        key.press("Space")
        self.assertEqual(key.get_attribute("aria-pressed"), "false")
        pg.locator("[data-viz-theme-toggle]").click()
        pg.wait_for_function("""() => {
            const opt = echarts.getInstanceByDom(document.querySelector('#trend-chart')).getOption();
            return opt.legend[0].selected[opt.series[0].name]===false && opt.series[0].itemStyle.color===VizCharts.tokens().series[0];
        }""")
        self.assertEqual(key.get_attribute("aria-pressed"), "false")
        pg.locator("#records th button").nth(4).click()
        pg.locator('#records [data-table-page="1"]').press("Enter")
        self.assertTrue(pg.locator('#records [data-table-page="1"]:focus').count())
        pg.locator("#records tbody tr").first.press("Enter")
        self.assertTrue(pg.locator("#row-detail.is-active").is_visible())
        page_png(pg,800,1,[])
        self.assertTrue(pg.locator("#dates").is_visible())
        pg.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertFalse(pg.locator("#dates").is_visible())
        self.assertEqual(pg.locator("#scope [data-choice]:visible").get_attribute("data-choice"), "门店")
        self.assertEqual(pg.locator("#trend-metric button:visible").all_text_contents(), ["订单"])
        self.assertIn("14 天", pg.locator("#range-caption").inner_text())
        self.assertEqual(pg.locator("#records [aria-sort=ascending] span").inner_text().strip(), "↑")
        self.assertEqual(pg.locator(".dash-table-pages").inner_text().strip(), "2 / 6")

    def test_dashboard_live_range_and_keyboard(self):
        from export_png import page_png
        pg = self.dashboard(360)
        def count():
            return pg.locator("#records").evaluate("t=>t.config.rows.length")
        initial = pg.locator("#trend-chart").bounding_box()["y"]
        page_png(pg,360,1,[])
        preset = pg.locator('[data-preset="14"]')
        preset.press("Enter")
        self.assertEqual(count(), 168)
        self.assertEqual(preset.get_attribute("aria-pressed"), "true")
        pg.keyboard.press("Tab")
        self.assertEqual(pg.locator(":focus").get_attribute("data-preset"), "30")
        pg.locator("#scope select[data-filter=channel]").select_option("门店")
        self.assertAlmostEqual(pg.locator("#trend-chart").bounding_box()["y"], initial, delta=1)
        self.assertEqual(count(), 56)
        start, end = pg.locator("[data-start]"), pg.locator("[data-end]")
        self.assertFalse(pg.locator("[data-apply]").count())
        for bad in ("","2026-04-10","2026-05-01"):
            end.fill(bad)
            self.assertEqual(end.get_attribute("aria-invalid"), "true")
            self.assertIn("2026-04-16", pg.locator(".range-status").inner_text())
            self.assertEqual(count(), 56)
        end.press("Escape")
        self.assertEqual(end.input_value(), "2026-04-29")
        self.assertFalse(pg.locator(".range-status").is_visible())
        start.fill("2026-04-22")
        self.assertEqual(count(), 32)
        end.fill("2026-04-22")
        self.assertEqual(count(), 4)
        self.assertIn("1 天", pg.locator("#range-caption").inner_text())
        self.assertAlmostEqual(pg.locator("#trend-chart").bounding_box()["y"], initial, delta=1)

    def test_date_range_manual_apply_and_cancel(self):
        pg = self.dashboard()
        pg.locator("#dates").evaluate("e=>{e.removeAttribute('live');e.bounds=e.bounds}")
        start = pg.locator("[data-start]")
        start.fill("2026-04-29")
        self.assertIn("尚未应用", pg.locator(".range-status").inner_text())
        self.assertIn("60 天", pg.locator("#range-caption").inner_text())
        start.press("Escape")
        self.assertTrue(pg.locator(".dash-filter-reset").is_disabled())
        self.assertEqual(start.input_value(), "2026-03-01")
        start.fill("2026-04-29")
        pg.locator("[data-apply]").click()
        self.assertIn("1 天", pg.locator("#range-caption").inner_text())

    def test_dashboard_pinned_filters_and_inline_detail(self):
        pg = self.dashboard(360, "dark")
        pg.locator('[data-preset="14"]').tap()
        pg.evaluate("scrollTo(0,document.body.scrollHeight)")
        summary = pg.locator(".dash-filter-summary")
        summary.wait_for(state="visible")
        self.assertIn("2026-04-16", summary.inner_text())
        row = pg.locator("#records tr[data-row-key]").last
        row.tap()
        detail = pg.locator("#row-detail")
        self.assertTrue(row.evaluate("e=>e.nextElementSibling.querySelector('#row-detail')!==null"))
        self.assertTrue(detail.evaluate("e=>e.getBoundingClientRect().bottom<=innerHeight"))
        row.press("Escape")
        self.assertEqual(row.get_attribute("aria-expanded"), "false")
        self.assertFalse(detail.count())
        row.press("Space")
        pg.locator('[data-table-page="1"]').tap()
        self.assertFalse(detail.count())
        self.assertTrue(pg.locator("#records tbody tr").first.evaluate("r=>r===document.activeElement"))
        self.assertTrue(pg.locator("#records tbody tr").first.evaluate(
            "r=>r.getBoundingClientRect().top>=46&&r.getBoundingClientRect().bottom<=innerHeight"))
        y = pg.evaluate("scrollY")
        summary.tap()
        pg.locator("#scope select[data-filter=channel]").select_option("门店")
        self.assertIn("门店", summary.inner_text())
        self.assertEqual(pg.locator("#records").evaluate("e=>e.config.rows.length"), 56)
        self.assertAlmostEqual(pg.evaluate("scrollY"), y, delta=2)
        pg.keyboard.press("Escape")
        self.assertTrue(summary.evaluate("e=>e===document.activeElement&&e.getAttribute('aria-expanded')==='false'"))
        summary.press("Enter")
        pg.locator(".dash-filter-reset").tap()
        self.assertEqual(pg.locator("#records").evaluate("e=>e.config.rows.length"), 720)
        self.assertTrue(pg.locator(".dash-filter-reset").is_disabled())
        pg.mouse.click(25,600)
        self.assertEqual(summary.get_attribute("aria-expanded"), "false")
        pg.evaluate("scrollTo(0,0)")
        summary.wait_for(state="hidden")
        self.assertFalse(pg.locator("#filters .viz-controls").evaluate("e=>e.inert"))

    def test_dashboard_last_series_stays_visible(self):
        pg = self.dashboard()
        pg.locator('[data-preset="14"]').click()
        keys = pg.locator("#trend-key button")
        keys.first.press("Enter")
        self.assertTrue(keys.first.evaluate("e=>e===document.activeElement"))
        self.assertTrue(keys.last.is_disabled())
        keys.last.press("Space")
        self.assertEqual(keys.last.get_attribute("aria-pressed"), "true")
        keys.first.press("Enter")
        self.assertTrue(keys.last.is_enabled())
        pg.locator("#scope select[data-filter=channel]").select_option("门店")
        self.assertTrue(pg.locator("#compare-key button").is_disabled())
        pg.locator("#trend-breakdown").evaluate("""s=>{
            for(const v of ["region","","channel"]){
                s.value=v;s.dispatchEvent(new Event("change",{bubbles:true}))
            }
        }""")
        self.assertEqual(keys.all_inner_texts(), ["门店"])

    def test_dashboard_mobile_records(self):
        pg = self.dashboard(320, "dark")
        for group in ("#dates button", "#scope select", "#trend-metric button", "#records [data-table-page]"):
            self.assertGreaterEqual(pg.locator(group).first.bounding_box()["height"], 44)
        for snapshot in (False, True):
            pg.evaluate("v=>document.documentElement.toggleAttribute('data-viz-snapshot',v)", snapshot)
            self.assertTrue(pg.locator("#records").evaluate("""table=>{
                const bounds = table.getBoundingClientRect();
                return [...table.querySelectorAll('tbody tr')].every(row=>{
                    const box = row.getBoundingClientRect();
                    return row.cells.length===7 && [...row.cells].every(cell=>{
                        const r=cell.getBoundingClientRect();
                        return r.width>0 && r.left>=bounds.left && r.right<=bounds.right+1 && r.bottom<=box.bottom;
                    });
                });
            }"""), snapshot)
        self.assertEqual(pg.locator("#records tbody tr").first.locator("td").last.get_attribute("data-label"), "净营收(元)")

    def test_dashboard_missing_days_and_delta(self):
        pg = self.dashboard(csv="date,region,channel,orders,revenue,refunds\n"
            "2026-01-01,A,B,1,12,1\n2026-01-02,A,B,0,0,0\n2026-01-04,A,B,2,27,1\n2026-01-05,A,B,1,10,0")
        self.assertEqual(pg.locator("#kpi-aov").evaluate("e=>e.config.trendValues"), [12,None,None,13.5,10])
        self.assertEqual(pg.locator("#kpi-net path").get_attribute("d").count("M"), 2)
        self.assertEqual(pg.locator("#trend-chart").evaluate("el=>echarts.getInstanceByDom(el).getOption().series[0].data"),
                         [12,0,None,27,10])
        metric = pg.locator("#kpi-net")
        metric.evaluate("e=>e.config={value:27,delta:1.25}")
        self.assertEqual(metric.locator(".dash-metric-delta").inner_text(), "+125.0%")
        metric.evaluate("e=>e.config={value:27,delta:0.5,deltaFormat:'number'}")
        self.assertEqual(metric.locator(".dash-metric-delta").inner_text(), "+0.5")

    def test_explorer_snapshot_keeps_selected_filter_label(self):
        import render, subprocess
        with tempfile.TemporaryDirectory() as tmp:
            csv, fragment = Path(tmp)/"sales.csv", Path(tmp)/"view.html"
            csv.write_text("date,site,sales\n2026-01-01,North,16\n2026-01-02,North,20\n2026-01-02,South,40\n",encoding="utf-8")
            subprocess.run([sys.executable, "-B", render.ROOT/"scripts/make_explorer.py", csv, fragment,
                            "--trend", "sales", "--filter", "site", "--lang", "en"], check=True, capture_output=True)
            pg = self.open_page(render.render(fragment.read_text(encoding="utf-8"), "Daily", "en"), "explorer", 360)
        select = pg.locator("dash-filters select")
        select.select_option(label="North")
        self.assertEqual(pg.locator("#viz-summary dd").inner_text(), "36")
        self.assertEqual(pg.locator("dash-table tbody tr").count(), 2)
        pg.locator(".dash-filter-reset").tap()
        self.assertEqual(pg.locator("#viz-summary dd").inner_text(), "76")
        select.select_option(label="North")
        pg.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertFalse(select.is_visible())
        label = pg.locator("dash-filters label")
        self.assertTrue(label.is_visible())
        self.assertIn("North", label.evaluate("e=>getComputedStyle(e,'::after').content"))
        pg.locator("dash-filters").evaluate("e=>e.value={}")
        self.assertFalse(label.is_visible())

    def test_wide_records_fit_after_sort_export_and_resize(self):
        import render
        pg = self.open_page(render.render("""<dash-table id="t" wrap></dash-table>
            <script>document.querySelector('#t').config={
              columns:['Date','Dispatch location','Items sold','Sales (USD)','Returns (USD)']
                .map((label,field)=>({label,field,nowrap:true})),
              rows:[['2026-01-01','North District Depot',18,94,12],['2026-01-02','Station',9,81,0]]
            }</script>""", "Records", "en"), "table", 320)
        pg.locator("th button").nth(2).tap()
        self.assertEqual(pg.locator("tbody td").first.inner_text(), "2026-01-02")
        pg.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertEqual(pg.locator("th:visible").count(), 1)
        self.assertTrue(pg.locator("dash-table").evaluate("e=>e.scrollWidth<=e.clientWidth+1"))
        self.assertIn("Returns (USD)", pg.locator("td").last.evaluate("e=>getComputedStyle(e,'::before').content"))
        pg.evaluate("document.documentElement.removeAttribute('data-viz-snapshot')")
        pg.set_viewport_size({"width":1024,"height":720})
        pg.wait_for_function("getComputedStyle(document.querySelector('tbody tr')).display==='table-row'")
        self.assertEqual(pg.locator("th:visible").count(), 5)

    def test_offline_dashboard_theme(self):
        pg = self.dashboard()
        option = 'echarts.getInstanceByDom(document.querySelector("#share-chart")).getOption().series[0].itemStyle.borderColor'
        self.assertEqual(pg.evaluate(option), pg.evaluate("VizCharts.tokens().card"))
        old = pg.evaluate(option)
        pg.emulate_media(color_scheme="dark")
        pg.wait_for_function("old=>" + option + "!==old", arg=old)
        self.assertEqual(pg.evaluate(option), pg.evaluate("VizCharts.tokens().card"))
        pg.locator("[data-viz-theme-toggle]").click()
        pg.wait_for_function("document.documentElement.dataset.vizTheme === 'light' && " + option + " === VizCharts.tokens().card")
        self.assertEqual(pg.locator("[data-viz-theme-toggle]").get_attribute("aria-label"), "切换至黑暗主题")
        self.assertEqual(pg.evaluate(option), pg.evaluate("VizCharts.tokens().card"))

    def test_manual_theme_toggle_redraws_echarts(self):
        import render
        html = render.render(
            '<div id="chart" style="height:280px" role="img" aria-label="Demo"></div>'
            '<script>VizCharts.mount(document.getElementById("chart"),'
            '{xAxis:{type:"category",data:["A","B"]},yAxis:{type:"value"},'
            'series:[{type:"bar",data:[1,2]}]}).then(chart=>window.chart=chart)</script>',
            "Theme", "en")
        page = self.open_page(html, "theme", width=800, theme="light")
        page.wait_for_function("window.chart")
        self.assertEqual(page.evaluate("VizTheme.theme"), "light")
        self.assertEqual(page.evaluate("VizTheme.preference"), "auto")
        self.assertIsNone(page.evaluate("document.documentElement.dataset.vizTheme || null"))
        toggle = page.locator("[data-viz-theme-toggle]")
        self.assertEqual(toggle.get_attribute("aria-label"), "Switch to dark theme")
        axis_color = "window.chart.instance.getOption().xAxis[0].axisLabel.color"
        before = page.evaluate(axis_color)
        toggle.click()
        page.wait_for_function("document.documentElement.dataset.vizTheme === 'dark'")
        self.assertEqual(page.evaluate("VizTheme.theme"), "dark")
        self.assertEqual(page.evaluate("VizTheme.preference"), "dark")
        self.assertEqual(toggle.get_attribute("aria-label"), "Switch to light theme")
        after = page.evaluate(axis_color)
        self.assertNotEqual(before, after)
        self.assertEqual(after, page.evaluate("VizCharts.tokens().muted"))
        toggle.click()
        self.assertEqual(page.evaluate("VizTheme.theme"), "light")
        self.assertEqual(page.evaluate("VizTheme.preference"), "light")
        self.assertEqual(page.evaluate(axis_color), before)
        page.evaluate("window.__themeEvents=[];document.addEventListener('viz-theme-change',e=>window.__themeEvents.push(e.detail))")
        page.evaluate("VizTheme.set('dark')")
        self.assertEqual(page.evaluate("window.__themeEvents.at(-1)"), {"theme": "dark", "preference": "dark"})
        page.evaluate("VizTheme.set('auto')")
        self.assertEqual(page.evaluate("VizTheme.preference"), "auto")
        self.assertEqual(page.evaluate("VizTheme.theme"), "light")
        self.assertIsNone(page.evaluate("document.documentElement.dataset.vizTheme || null"))
        self.assertEqual(page.evaluate("window.__themeEvents.at(-1)"), {"theme": "light", "preference": "auto"})
        with self.assertRaises(Exception):
            page.evaluate("VizTheme.set('sepia')")

    def test_theme_preference_persists_across_reload(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "theme.html"
            path.write_text(render.render("<h1>Theme</h1><p>Persist the choice.</p>", "Theme", "en"), encoding="utf-8")
            page = self.browser.new_page(viewport=dict(width=800, height=720), color_scheme="light",
                                         reduced_motion="reduce", service_workers="block")
            self.addCleanup(page.context.close)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(path.as_uri())
            page.locator("[data-viz-theme-toggle]").click()
            page.wait_for_function("document.documentElement.dataset.vizTheme === 'dark'")
            page.reload()
            self.assertEqual(page.evaluate("VizTheme.theme"), "dark")
            self.assertEqual(page.evaluate("VizTheme.preference"), "dark")
            self.assertEqual(page.evaluate("document.documentElement.dataset.vizTheme"), "dark")
            self.assertEqual(page.evaluate("localStorage.getItem('visualize:theme')"), "dark")
            page.evaluate("VizTheme.set('auto')")
            page.reload()
            self.assertEqual(page.evaluate("VizTheme.theme"), "light")
            self.assertEqual(page.evaluate("VizTheme.preference"), "auto")
            self.assertEqual(errors, [])

    def test_graph_focus_feedback_and_restore(self):
        from check_page import PROBE
        cfg = """{links:[['Plan','Make','Start'],['Make','Test','Sample'],['Test','Make','Rework'],
                          ['Test','Ship','Passed'],['Plan','Ship','Priority']],
                  selected:null,onSelect:n=>(window.picks??=[]).push(n)}"""
        page = self.render("graph", cfg, width=920)
        all_edges = page.locator(".vf-graph .vf-edge")
        active = page.locator(".vf-edge[data-active=true]")
        reset = page.get_by_role("button", name="Show all")
        self.assertEqual(active.count(), 5)
        self.assertEqual(all_edges.locator("[stroke-dasharray]").count(), 1)
        self.assertEqual(page.locator(".vf-edge-label,.vf-graph-key li").count(), 5)
        self.assertGreaterEqual(page.locator(".vf-edge-label").count(), 4)
        self.assertTrue(any(t.get("type")=="node" and t["changed"] and "4/4 nodes" in t["summary"] for t in page.evaluate(PROBE)))
        self.assertEqual(reset.get_attribute("aria-pressed"), "true")
        page.evaluate("window.picks=[]")
        page.get_by_role("button", name="Make").press("Enter")
        self.assertEqual(active.count(), 3)
        self.assertEqual(active.evaluate_all("es=>new Set(es.map(e=>e.getAttribute('color'))).size"), 2)
        self.assertEqual(page.locator(".vf-graph-detail li").all_inner_texts(),
                         ["Incoming Plan → Make · Start","Outgoing Make → Test · Sample","Incoming Test → Make · Rework"])
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_function("document.querySelector('.vf-graph').clientWidth<500")
        self.assertEqual(active.count(), 3)
        reset.press("Space")
        self.assertEqual(page.evaluate("window.picks"), ["Make", None])
        self.assertEqual(active.count(), 5)
        self.assertEqual(page.locator(".vf-edge-label,.vf-graph-key li").count(), 5)
        self.assertLessEqual(page.evaluate(self.metrics)["width"], 361)
        page.evaluate("document.querySelector('.vf-edge').dataset.from='wrong'")
        self.assertTrue(any(t.get("failure") and "graph" in t["summary"] for t in page.evaluate(PROBE)))

    def test_optional_direction_groups(self):
        from check_page import PROBE
        cfg = dict(links=[["A","B","fast"],["A","B","slow"],["B","C"],["C","B"],["C","D"]],
                   directions=["Predecessors","Successors"])
        for width,theme in [(320,"dark"),(880,"light")]:
            page = self.render("graph",cfg,width,theme)
            panels = page.locator(".vf-directions section")
            self.assertEqual(panels.count(),0)
            checks = page.evaluate(PROBE)
            self.assertTrue(any(x.get("type")=="node" and x["changed"] for x in checks), checks)
            for name,left,right in [("B",["A","C"],["C"]),("A",[],["B"]),("D",["C"],[])]:
                page.get_by_role("button", name=name, exact=True).click()
                self.assertEqual(panels.count(),2)
                for i,expected in enumerate([left,right]):
                    box = panels.nth(i)
                    self.assertEqual(box.locator("b").inner_text(),cfg["directions"][i])
                    self.assertEqual(box.locator("li").evaluate_all("es=>es.map(e=>e.dataset.neighbor)"),expected)
                    if not expected:self.assertEqual(box.locator(".vf-empty").inner_text(),"None")
                self.assertEqual(page.locator(".vf-incoming").count(),len(left))
                self.assertEqual(page.locator(".vf-outgoing").count(),len(right))
                if name=="B":self.assertIn("fast / slow",panels.first.inner_text())
                self.assertLessEqual(page.evaluate(self.metrics)["width"],width+1)
            page.get_by_role("button",name="Show all").click()
            self.assertEqual(page.locator(".vf-incoming,.vf-outgoing,.vf-directions").count(),0)
            page.evaluate("document.querySelector('.vf-edge').dataset.to='other'")
            self.assertTrue(any(x.get("failure") for x in page.evaluate(PROBE)))

    def test_graph_legacy_and_static(self):
        cfg = {"links":[["A","B","first"],["B","C","next"],["C","A","review"]]}
        page = self.render("graph", cfg, theme="dark")
        self.assertEqual(page.locator(".vf-station[aria-pressed=true]").inner_text(), "A")
        self.assertEqual(page.locator(".vf-edge[data-active=true]").count(), 2)
        self.assertEqual(page.locator("[data-viz-probe=overview]").count(), 0)
        page = self.render("graph", dict(cfg, static=True, selected=None))
        self.assertEqual(page.locator(".vf button").count(), 0)
        self.assertEqual(page.locator(".vf-edge[data-return]").count(), 1)
        self.assertEqual(page.locator(".vf-edge-label,.vf-graph-key li").count(), 3)

    def test_single_sheet_detection(self):
        from check_page import single_sheet
        pg = self.open_page("<figure>One</figure><figure>Two</figure>", "print", width=800)
        self.assertEqual(single_sheet(pg), ["portrait","landscape"])
        pg.add_style_tag(content="@media print and (max-width:900px){figure+figure{break-before:page}}")
        self.assertEqual(single_sheet(pg), ["landscape"])
        pg.add_style_tag(content="@media print{figure+figure{break-before:page}}")
        self.assertEqual(single_sheet(pg), [])
        self.assertFalse(pg.evaluate("matchMedia('print').matches"))

    def test_csv_app_preserves_last_row_and_updates(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, src, out = [root / name for name in ["rows.csv","src.html","out.html"]]
            data.write_text("id,label,hidden\n01,plain,PRIVATE\n02,</script><img>,PRIVATE", encoding="utf-8")
            src.write_text('<form id="list" class="panel"><output></output></form><script>document.querySelector("output").textContent='
                           'csvRows.map(x=>x.id+" "+x.label).join(" / ")</script>', encoding="utf-8")
            args = ["render.py", str(src), str(out), "--app", "--csv", str(data), "--columns", "id", "label"]
            with patch.object(sys, "argv", args):
                self.assertEqual(render.main(), 0)
            html = out.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE", html)
            self.assertNotIn("</script><img>", html)
            pg = self.open_page(html, "csv-app", width=800)
            self.assertEqual(pg.locator("output").inner_text(), "01 plain / 02 </script><img>")
            self.assertEqual(pg.locator("img").count(), 0)
            # A saved fragment can be re-used offline or refreshed with another file.
            import io
            with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(src.read_bytes()))), \
                    patch.object(sys, "argv", [args[0], "-", *args[2:]]):
                self.assertEqual(render.main(), 0)
            fragment = out.with_suffix(".fragment.html")
            data.write_text("id,label\n03,third\n", encoding="utf-8")
            with patch.object(sys, "argv", [args[0], str(fragment), *args[2:]]):
                self.assertEqual(render.main(), 0)
            html = out.read_text(encoding="utf-8")
            self.assertEqual(html.count("const csvRows="), 1)
            pg = self.open_page(html, "csv-refresh", width=800)
            self.assertEqual(pg.locator("output").inner_text(), "03 third")

    def test_lookup_cross_field_search_with_filters(self):
        import render
        note = "A very long note with more than one word, including Märchen."
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "entries.csv"
            f.write_text('name,zone,format,detail\nMärchen,E,CD,short\n'
                         f'Other,E,LP,"{note}"\nMärchen,W,LP,no\nExtra,E,LP,no\n', encoding="utf-8")
            raw = render.csv_view(f, None, "Catalog", False, "en", filters=["zone","format"])
        pg = self.open_page(render.render(raw, "Catalog", "en"), "catalog")
        from check_page import PROBE
        probes = pg.evaluate(PROBE)
        self.assertTrue(any(t.get("type") == "lookup" and "2 filters" in t["summary"] for t in probes), probes)
        self.assertEqual(pg.get_by_role("searchbox").input_value(), "")
        pg.get_by_role("searchbox").fill("MÄRCHEN")
        self.assertEqual(pg.locator("tbody tr").count(), 3)
        pg.locator("select").first.select_option("E")
        pg.locator("select").last.select_option("LP")
        self.assertEqual(pg.locator("tbody td").all_text_contents(), ["Other","E","LP",note])
        pg.get_by_role("searchbox").fill("not in catalog")
        self.assertEqual(pg.locator("tbody").inner_text().strip(), "No matches")
        pg.get_by_role("button", name="Clear").click()
        self.assertEqual(pg.locator("tbody tr").count(), 4)

    def test_lookup_snapshot_keeps_readings_without_touch_spacing(self):
        import render, struct
        from export_png import page_png
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "orders.csv"
            f.write_text("id,area,orders\n" + "".join(f"{i},R{i%4},{i+10}\n" for i in range(24)), encoding="utf-8")
            raw = render.csv_view(f, None, "Orders", False, "en", filters=["area"])
        pg = self.open_page(render.render(raw, "Orders", "en"), "lookup", width=800)
        cell = pg.locator("tbody td").first
        font = cell.evaluate("el=>getComputedStyle(el).fontSize")
        search = pg.get_by_role("searchbox")
        self.assertGreaterEqual(search.bounding_box()["height"], 44)
        image = page_png(pg, 800, 1, [])
        self.assertLess(struct.unpack(">II", image[16:24])[1], 730)
        self.assertGreaterEqual(search.bounding_box()["height"], 44)
        pg.locator("select").select_option("R2")
        search.fill("22")
        pg.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertTrue(search.is_visible())
        self.assertTrue(pg.locator("select").is_visible())
        self.assertEqual(pg.locator("tbody td").all_text_contents(), ["22", "R2", "32"])
        self.assertEqual(cell.evaluate("el=>getComputedStyle(el).fontSize"), font)
        self.assertFalse(pg.get_by_role("button", name="Clear").is_visible())

    def test_named_filters_intersect(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "values.csv"
            f.write_text("id,lang,group\n" + "".join(f"{i},L{i%37},G{i%4}\n" for i in range(938)), encoding="utf-8")
            fragment = render.csv_view(f, None, "Index", False, "en", filters=["lang","group"])
        pg = self.open_page(render.render(fragment, "Index", "en"), "lookup")
        menus = pg.locator(".vf-find select")
        self.assertEqual(menus.nth(0).locator("option").count(), 38)
        menus.nth(0).select_option("L36")
        menus.nth(1).select_option("G3")
        expected = [str(i) for i in range(938) if i%37==36 and i%4==3]
        self.assertEqual(pg.locator("tbody tr td:first-child").all_text_contents(), expected)
        pg.get_by_role("button", name="Clear").click()
        self.assertEqual(pg.locator("tbody tr").count(), 30)
        from check_page import PROBE
        self.assertTrue(any(t.get("type")=="lookup" and "938 rows" in t["summary"] for t in pg.evaluate(PROBE)))

    def test_mobile_search_results(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "data.csv"
            f.write_text("id,title,category,detail,qty\n" + "".join(
                f"{i},Item {i},T{i%15},{'long note '*4 if i==1 else 'brief'},{i%3}\n" for i in range(95)), encoding="utf-8")
            raw = render.csv_view(f, None, "Index", False, "en", filters=["category"])
        pg = self.open_page(render.render(raw,"Index","en"), "records")
        self.assertLess(pg.locator('caption').bounding_box()['height'],50)
        self.assertLess(pg.get_by_role("button",name="Next page").bounding_box()["y"],720)
        pg.get_by_role("button",name="Next page").click()
        self.assertEqual(pg.locator("tbody td").first.inner_text(),"30")
        pg.locator('select').select_option("T0")
        pg.locator('input[type="search"]').fill("Item 75")
        self.assertEqual(pg.locator("tbody td").all_text_contents(),["75","Item 75","T0","brief","0"])
        pg.get_by_role("button",name="Clear").click()
        self.assertEqual(pg.locator("tbody tr").count(),30)

    def test_funnel_denominators_and_gaps(self):
        page = self.render("funnel", {"rows": [["Initial", 20], ["Next", 5], ["More", 8],
                                               ["Unknown", None], ["Zero", 0], ["Up", 1]]})
        rows = page.locator(".va-row")
        self.assertIn("25%", rows.nth(1).inner_text())
        self.assertIn("75%", page.locator(".va-detail").inner_text())
        rows.nth(2).tap()
        info = page.locator(".va-detail")
        self.assertIn("160%", info.inner_text())
        self.assertIn("60%", info.inner_text())
        self.assertIn("40%", rows.nth(2).inner_text())
        rows.nth(2).press("ArrowDown")
        self.assertEqual(rows.nth(3).get_attribute("aria-pressed"), "true")
        self.assertNotIn("%", info.inner_text())
        rows.nth(5).tap()
        self.assertNotIn("%", info.inner_text())
        self.assertEqual(rows.nth(4).locator(".va-level").bounding_box()["width"], 0)

    def test_box_statistics(self):
        page = self.render("box", {"series": [
            {"name": "A", "data": [100,0,2,None,3,1,4]},
            {"name": "B", "summary": [-6,-3,0,2,8], "n": 12, "outliers": [15]},
            {"name": "C", "data": [1,1,1]}, {"name": "D", "data": [None]},
        ]})
        info = page.locator(".va-detail dd")
        self.assertEqual(info.all_inner_texts(), ["0","1.25","2.5","3.75","4","2.5"])
        self.assertEqual(page.locator(".va-outlier").count(), 2)
        rows = page.locator(".va-row")
        rows.nth(1).tap()
        self.assertEqual(info.all_inner_texts(), ["-6","-3","0","2","8","5"])
        rows.nth(2).press("Enter")
        self.assertEqual(info.all_inner_texts(), ["1","1","1","1","1","0"])
        rows.nth(3).tap()
        self.assertIn("N/A",page.locator(".va-detail").inner_text())
        self.assertEqual(page.locator(".va-row").nth(3).locator("svg").count(), 0)
        for whiskers,lo,hi in (("minMax","0","100"),([.1,.9],"0.5","52")):
            other = self.render("box", {"whiskers":whiskers, "series":[["A",[0,1,2,3,4,100]]]}, 736, "dark")
            d = other.locator(".va-detail dd").all_inner_texts()
            self.assertEqual([d[0],d[4]],[lo,hi])

    def test_intervals(self):
        page = self.render("interval", {"rows":[["A",-1,0,1],["B",2,None,5]],"reference":0})
        self.assertEqual(page.locator(".va-dot").count(), 1)
        self.assertIn("Includes", page.locator(".va-detail").inner_text())
        page.locator(".va-row").nth(1).press("Space")
        self.assertIn("Above",page.locator(".va-detail").inner_text())
        self.assertEqual(page.locator(".va-detail dd").first.inner_text(),"3")
        self.assertTrue(page.evaluate("""() => {
            try { Viz.interval({rows:[["inverted",2,1,0]]}); return false; }
            catch (e) { return /ordered/.test(e.message); }
        }"""))


    def test_geo_dateline(self):
        page = self.render("geo", {"points":[["west",179,10,0],["east",-179,12,7],["north",-180,14,None]],"connect":True,"unit":" mm"})
        self.assertEqual(page.locator(".vg-stage circle").count(),3)
        pins=page.locator(".vg-stage circle")
        x=[float(v) for v in pins.evaluate_all("(nodes)=>nodes.map(e=>e.getAttribute('cx'))")]
        self.assertGreater(x[1],x[0])
        self.assertAlmostEqual((x[0]+x[1])/2,x[2],places=1)
        self.assertAlmostEqual(x[1]-x[0], (float(pins.nth(0).get_attribute("cy"))-float(pins.nth(2).get_attribute("cy")))*0.489,delta=.2)
        self.assertIn("0 mm",page.locator(".vg-details").inner_text())
        pins.nth(1).tap()
        self.assertEqual(page.locator(".vg-number").inner_text(),"7 mm")
        page.locator("select").select_option(index=2)
        self.assertEqual(page.locator(".vg-number").inner_text(),"N/A")
        self.assertIn("north",page.locator(".vg-details").inner_text())
        self.assertTrue(page.evaluate("""() => {
            try { Viz.geo({points:[['error',12,180]]}); return false; }
            catch (e) { return /longitude/.test(e.message); }
        }"""))

    def test_geo_holes_and_multipolygons(self):
        def feature(name,kind,coords):
            return {"type":"Feature","properties":{"name":name},"geometry":{"type":kind,"coordinates":coords}}
        def rect(x,y,w):
            return [[x,y],[x+w,y],[x+w,y+w],[x,y+w],[x,y]]
        geo = {"type":"FeatureCollection","features":[
            feature("outer","Polygon",[rect(0,0,9),rect(2,2,5)]),
            feature("islands","MultiPolygon",[[rect(3,3,2)],[rect(10,0,2)]]),
            feature("guide","LineString",[[0,0],[9,0]])]}
        p=self.render("geo",{"geojson":geo,"values":{"outer":1,"islands":3},"projection":"equirectangular","grid":False},736,"dark")
        shapes=p.locator("path.vg-shape")
        self.assertEqual(shapes.count(),3)
        self.assertEqual(shapes.first.get_attribute('fill-rule'),'evenodd')
        self.assertFalse(shapes.first.evaluate("el => {const b=el.getBBox();return el.isPointInFill(new DOMPoint(b.x+b.width/2,b.y+b.height/2))}"))
        shapes.nth(2).click()
        self.assertEqual(p.locator(".vg-number").inner_text(),"3")
        self.assertEqual(p.locator("path.is-selected").count(),2)
        self.assertEqual(p.locator("path.vg-path").count(),1)
        phone=self.render("geo",{"geojson":geo,"grid":False})
        phone.locator("path.vg-shape").nth(1).tap()
        self.assertIn("islands", phone.locator(".vg-details").inner_text())

    def test_linked_real_spacing_and_selection(self):
        page = self.render("linked", {"dates":["2024-02-28","2024-02-29","2024-03-03","2024-03-04"],"index":1,
            "panels":[{"name":"Total","data":[1,2,3,0]}, {"name":"Mass","unit":" kg","data":[18000,60000,None,12000]}]})
        def check_x():
            positions=page.locator(".vl-line").evaluate_all("els=>els.map(e=>e.getBoundingClientRect().x)")
            self.assertEqual(len(positions), 2)
            self.assertAlmostEqual(*positions, delta=0.2)
            coords=page.locator(".vl-plot").first.locator("circle:not(.vl-pin)").evaluate_all(
                "els=>els.map(e=>e.getBoundingClientRect().x + e.getBoundingClientRect().width/2)")
            self.assertAlmostEqual((coords[2]-coords[1])/(coords[1]-coords[0]), 3, delta=.01)
            return coords,positions[0]
        coords,x=check_x()
        self.assertAlmostEqual(coords[1],x,delta=.2)
        page.locator(".vl-plot").last.press("ArrowRight")
        self.assertEqual(page.locator(".vl-value").all_inner_texts(),["3","N/A"])
        self.assertEqual(page.locator(".vl-pin:visible").count(),1)
        self.assertEqual(page.locator(".vl-plot").last.locator("path[stroke-linejoin=round]").get_attribute("d").count("M"),2)
        elem=page.locator(".vl-plot").first.bounding_box()
        page.touchscreen.tap(coords[0],elem["y"]+40)
        self.assertEqual(page.locator("select").input_value(),"0")
        page.set_viewport_size(dict(width=780,height=650))
        page.wait_for_function("document.querySelector('.vl-plot svg').viewBox.baseVal.width > 600")
        coords,x=check_x()
        elem=page.locator(".vl-plot").last.bounding_box()
        page.mouse.move(coords[0],elem["y"]+45)
        page.mouse.down()
        page.mouse.move(coords[3],elem["y"]+45,steps=5)
        page.mouse.up()
        self.assertEqual(page.locator(".vl-value").all_inner_texts(),["0","12,000 kg"])
        self.assertEqual(page.locator("select").input_value(),"3")
        self.assertAlmostEqual(check_x()[1], coords[3], delta=.2)
        self.assertTrue(page.evaluate("""() => {
            try { Viz.linked({dates:['2025-02-29','2025-03-03'],panels:[{data:[1,2]}]}); return false; }
            catch (e) { return /dates/.test(e.message); }
        }"""))

    def test_indexed_preserves_cursor_gaps_and_readings(self):
        page = self.render("linked", {"x":[0,1,5,7],"compare":"first","indexed":True,
            "panels":[{"name":"A","data":[10,12,0,15]}, {"name":"B","unit":" kg","data":[800,None,400,1000]}]})
        chart = page.locator(".vl-combined")
        self.assertEqual(page.locator(".vl-change").all_inner_texts(), ["+50%","+25%"])
        self.assertEqual(chart.locator("[data-series=B]").get_attribute("d").count("M"), 2)
        chart.press("Home")
        chart.press("ArrowRight")
        self.assertEqual(page.locator(".vl-value").all_inner_texts(), ["12","N/A"])
        self.assertEqual(page.locator(".vl-ref").all_inner_texts(), ["Index 120",""])
        self.assertEqual(chart.locator(".vl-pin:visible").count(),1)
        page.locator(".vl-toggle").click()
        self.assertFalse(chart.is_visible())
        self.assertEqual(page.locator("select").input_value(),"1")
        page.locator(".vl-panel .vl-plot").first.press("ArrowRight")
        self.assertEqual(page.locator(".vl-value").all_inner_texts(), ["0","400 kg"])
        page.locator(".vl-toggle").click()
        self.assertEqual(page.locator(".vl-change").all_inner_texts(), ["−100%","−50%"])
        self.assertEqual(page.locator("select").input_value(),"2")

    def test_opt_in_control_memory_and_local_draft(self):
        import render
        source = render.figure_source("scene", """{
          controls:{v:['Level',0,6,2], group:['Group',['A','B'],0], subset:['Subset',['A','B','C'],[1],2]},
          initial:{private:'unrelated payload'},remember:'set-A',followUp:s=>'Explain level '+s.v,
          draw(s,ui){ui.stats([['Value',s.v],['Group',s.group],['Items',s.subset.join(',')]])}
        }""")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        html = Path(temp.name)/"state.html"
        html.write_text(render.render(source, "state", "en"),encoding="utf-8")
        p = self.browser.new_page(viewport=dict(width=320,height=700),has_touch=True)
        self.addCleanup(p.context.close)
        p.set_default_timeout(3000)
        p.add_init_script("""Object.defineProperty(navigator,"clipboard",{value:{
          writeText: async text=>{window.testCopied=text}
        }})""")
        p.goto(html.resolve().as_uri())
        p.locator("input[type=range]").press("ArrowRight")
        p.locator(".vf-switch button").last.tap()
        p.locator("input[type=checkbox]").first.check()
        saved=p.evaluate("JSON.stringify(localStorage)")
        self.assertNotIn("unrelated payload",saved)
        p.reload()
        self.assertEqual(p.locator("dd").all_inner_texts(),["3","1","0,1"])
        p.locator(".vf-draft").tap()
        self.assertEqual(p.locator("dialog textarea").input_value(),"Explain level 3")
        self.assertIsNone(p.evaluate("window.testCopied"))
        p.locator("dialog textarea").fill("Edited draft")
        p.locator("dialog .btn-primary").tap()
        self.assertEqual(p.evaluate("window.testCopied"),"Edited draft")
        self.assertLessEqual(p.locator("dialog").evaluate("d=>d.scrollWidth-d.clientWidth"),1)
        p.keyboard.press("Escape")
        p.locator(".vf-reset").tap()
        self.assertEqual(p.evaluate("localStorage.length"),0)
        p.reload()
        self.assertEqual(p.locator("dd").all_inner_texts(),["2","0","1"])
        p.evaluate("localStorage.setItem('visualize:scene:'+location.pathname+'#set-A','[bad')")
        p.reload()
        self.assertEqual(p.locator("dd").first.inner_text(),"2")
        p.add_init_script("""Object.defineProperty(window,'localStorage',{get(){throw new Error('unavailable')}})""")
        p.reload()
        self.assertIn("Storage unavailable",p.locator(".vf-save-error").inner_text())
        p.locator("input[type=range]").press("ArrowRight")
        self.assertEqual(p.locator("dd").first.inner_text(),"3")
        self.assertEqual(p.locator(".vf-save-error").count(),1)

    def test_bar_extrema(self):
        page = self.render("bars", {"rows":[["A",9],["B",5],["C",9],["D",None],["E",0],["F",3]],
            "highlight":["max","drop"],"unit":" m","order":"desc","annotations":[[5,"detail"]]})
        active=page.locator(".vf-bar-row.has-callout")
        self.assertEqual(active.count(),4)
        self.assertEqual(active.locator(".vf-category").all_inner_texts(),["A","C","B","F"])
        self.assertEqual(active.locator(".vf-annotation").all_inner_texts(),["Highest","Highest","Largest drop −4 m","detail"])
        colors=active.locator(".vf-track i").evaluate_all("els=>els.map(e=>getComputedStyle(e).backgroundColor)")
        self.assertNotEqual(colors[0],colors[2])
        nofall=self.render("bars",{"rows":[["A",0],["B",0],["C",4]],"highlight":["drop"]})
        self.assertFalse(nofall.locator(".vf-annotation").count())

    def test_pale_ink_and_named_controls(self):
        import render
        fragment = """<figure id="viz"></figure><script>
        Viz.scene({controls:{left:['Source',['On','Off']],right:['Filter',['On','Off']]},
        draw(s,ui){ui.add('A + B')}},document.querySelector('#viz'))</script>"""
        page = self.browser.new_page(viewport=dict(width=320,height=720))
        self.addCleanup(page.context.close)
        page.set_content(render.render(fragment, "options", "en"))
        self.assertEqual(page.locator(".vf-switch .vf-control-name").all_text_contents(), ["Source", "Filter"])
        self.assertFalse(page.evaluate(self.metrics)["contrast"])
        page.evaluate("""() => {
          const p=document.createElement('div');
          p.style.background='#fff';
          p.innerHTML='<strong style="color:var(--accent)">Faint</strong> <b style="color:#183f60">Dark</b> <button disabled style="color:#fff">Disabled</button> <i style="color:white;background:linear-gradient(black,gray)">Layer</i>';
          document.body.append(p)
        }""")
        faint=page.evaluate(self.metrics)["contrast"]
        self.assertEqual(len(faint),1,faint)
        self.assertIn("Faint",faint[0])

    def test_process_mass_balance_and_switches(self):
        cfg={"input":[0,80,40,5],"stages":[["Filter",.05],["Rinse",.125]],"unit":" L"}
        page=self.render("process",cfg)
        groups=page.locator(".vf-switch")
        self.assertEqual(groups.locator(".vf-control-name").all_text_contents(), ["Filter Loss","Rinse Loss"])
        def verify(steps, totals):
            self.assertEqual(page.locator(".vp-remaining").all_text_contents(),steps)
            self.assertEqual(page.locator(".vp-summary dd").all_text_contents(),totals)
            self.assertFalse(page.evaluate(self.metrics)["contrast"])
        verify(["40 L","38 L","33.25 L"], ["33.25 L","83.125%","0 L"])
        self.assertEqual(page.locator(".vp-loss strong").all_text_contents(),["2 L","4.75 L"])
        groups.nth(0).get_by_text("Off").tap()
        verify(["40 L","40 L","35 L"],["35 L","87.5%","+1.75 L"])
        groups.nth(1).get_by_text("Off").tap()
        verify(["40 L"]*3,["40 L","100%","+6.75 L"])
        page.locator("input").fill("0")
        verify(["0 L"]*3,["0 L","N/A","0 L"])
        page.locator("input").fill("80")
        groups.nth(0).locator("button").first.tap()
        verify(["80 L","76 L","76 L"],["76 L","95%","+9.5 L"])
        full=self.render("process",{"input":49,"stages":[["Drop",1],["Next",.5]],"switches":False},800,"dark")
        self.assertEqual(full.locator(".vp-loss strong").all_text_contents(),["49","0"])
        self.assertEqual(full.locator(".vp-summary dd").all_text_contents(),["0","0%","49"])
        self.assertFalse(full.locator(".vf button,.vf input").count())

    def test_compare_multiway_tie_and_tariffs(self):
        page=self.render("compare",{"range":[0,10,2],"focus":4,"better":"lower","prefix":"€",
            "series":[["Standard",0,4],["Pass",8,2],["Unlimited",19,0]]})
        seq=page.locator(".vf-total strong")
        self.assertEqual(seq.all_text_contents(),["€16","€16","€19"])
        winners=page.locator(".vf-best dt")
        self.assertEqual(winners.all_text_contents(),["Standard","Pass"])
        self.assertEqual(page.locator(".vf-total").evaluate_all("els=>new Set(els.map(e=>e.offsetTop)).size"),1)
        for v,win in [(0,"Standard"),(6,"Unlimited"),(10,"Unlimited"),(2,"Standard")]:
            page.locator("input").fill(str(v))
            self.assertEqual(winners.all_text_contents(),[win])
            self.assertEqual(seq.all_text_contents(),[f"€{v*4}",f"€{8+v*2}","€19"])
        page=self.render("compare",{"range":[1,3],"better":"higher","layout":"totals",
            "series":[["Alpha",-9,4],["Beta",0,0]]},720,"dark")
        self.assertEqual(page.locator(".vf-best dt").inner_text(),"Beta")
        page.locator("input").fill("3")
        self.assertEqual(page.locator(".vf-best dt").inner_text(),"Alpha")

    def test_projection_drag_geometry(self):
        import math
        for width,side,theme in [(320,"left","light"),(810,"right","dark")]:
            page=self.render("projection",{"range":[18,84,3],"focus":45,"height":2.5,"digits":3,
                "from":side,"unit":" m"},width,theme)
            control=page.locator("input")
            self.assertEqual(control.input_value(),"45")
            self.assertIn("2.500 m",page.locator(".vf-projections").inner_text())
            scale=None
            for n in (18,36,60,84,45):
                control.fill(str(n))
                expected=2.5/math.tan(math.radians(n))
                self.assertIn(f"{expected:.3f} m",page.locator(".vf-projections").inner_text())
                rod,beam,shadow=[page.locator(".vf-"+k).evaluate(
                    "e=>['x1','y1','x2','y2'].map(a=>+e.getAttribute(a))") for k in ("upright","beam","projected")]
                x,y,tip,end=shadow
                self.assertEqual([tip,end],beam[2:])
                self.assertEqual([x,y],rod[:2])
                actual=(y-rod[3])/2.5
                if scale is None: scale=actual
                self.assertAlmostEqual(actual,scale)
                self.assertAlmostEqual((tip-x)/scale,expected if side=="left" else -expected)
                self.assertAlmostEqual((beam[1]-y)*(x-tip),(rod[3]-y)*(beam[0]-tip))
                self.assertFalse(page.evaluate(self.metrics)["clipped"])

    def test_clock_hands_and_midnight(self):
        cfg={"times":["23:40","00:10","01:00"],"format":"12h","legend":True}
        for width in (320,480,820):
            page=self.render("clocks",cfg,width,"dark" if width==480 else "light")
            self.assertEqual(page.locator(".vp-elapsed span").all_text_contents(),["30 min","50 min"])
            self.assertEqual(page.locator("figcaption").all_text_contents(),["11:40 PM","12:10 AM","1:00 AM"])
            self.assertEqual(page.locator("figure").evaluate_all("els=>new Set(els.map(e=>e.offsetTop)).size"),1)
            for selector,expected in [(".vp-hour",[350,5,30]),(".vp-minute",[240,60,0])]:
                actual=page.locator(selector).evaluate_all("""els=>els.map(e=>{
                    const x=e.x2.baseVal.value-e.x1.baseVal.value,y=e.y2.baseVal.value-e.y1.baseVal.value;
                    return Math.round(360+Math.atan2(x,-y)*180/Math.PI)%360;
                })""")
                self.assertEqual(actual,expected)
            hits=page.locator(".vf svg").evaluate_all("""els=>els.filter(e=>{
                const tip=e.querySelector('.vp-minute'),x=tip.x2.baseVal.value,y=tip.y2.baseVal.value;
                return [...e.querySelectorAll('text')].some(el=>{
                    const b=el.getBBox();return b.x<=x&&x<=b.x+b.width&&b.y<=y&&y<=b.y+b.height
                })
            }).length""")
            self.assertFalse(hits)
        page=self.render("clocks",{"times":["06:00","08:30","10:00","13:10","14:40"]})
        self.assertEqual(page.locator(".vp-clock-column").count(),1)

    def test_dense_touch_alternatives(self):
        page=self.render("bridge",{"start":50,"changes":[[str(i),i-3] for i in range(9)]})
        selector=page.locator(".vf-bridge-select")
        self.assertTrue(selector.is_visible())
        self.assertGreaterEqual(selector.bounding_box()["height"],44)
        selector.select_option(index=4)
        self.assertEqual(page.locator(".vf-slice[aria-pressed=true]").get_attribute("data-index"),"4")
        page.locator(".vf-slice").nth(2).tap()
        self.assertEqual(selector.evaluate("e=>e.selectedIndex"),2)
        page=self.render("folds",{"size":[8,8],"folds":["L","U"]})
        expand=page.locator(".vf-enlarge")
        cell=page.locator(".vf-tile:enabled").first
        self.assertTrue(expand.is_visible())
        expand.tap()
        self.assertGreaterEqual(cell.bounding_box()["width"],44)
        cell.tap()
        selected=cell.get_attribute("aria-pressed")
        expand.tap()
        self.assertEqual(cell.get_attribute("aria-pressed"),selected)
        self.assertLessEqual(page.evaluate(self.metrics)["width"],321)
        self.assertLess(cell.bounding_box()["width"],44)
        page=self.render("flame",{"tree":["main",1000,[["first",420],["next",330,[["raster",94]]]]]})
        self.assertFalse(page.evaluate(self.metrics)["contrast"])

    def test_exact_dots_shared_axis_and_ties(self):
        for width in (320,820):
            page=self.render("dots",{"series":[["Lab",[1,3,3,3,5,9]],["Field",[1,2,2.01,4,7,9]],["Empty",[None]]],"unit":" mm"},width)
            self.assertEqual(page.locator(".va-sample-stat").all_text_contents(),["Median 3 mm","Median 3.005 mm","Median N/A"])
            self.assertEqual(page.locator(".va-dot").count(),12)
            a=page.locator(".va-dot").evaluate_all("""els=>els.map(e=>[+e.dataset.value,e.cx.baseVal.value,e.cy.baseVal.value,e.r.baseVal.value])""")
            self.assertEqual(a[0][1],a[6][1])
            self.assertEqual(a[5][1],a[11][1])
            self.assertEqual(len({p[2] for p in a if p[0]==3}),3)
            self.assertEqual(len({p[1] for p in a if p[0]==3}),1)
            for start in (0,6):
                for i,u in enumerate(a[start:start+6]):
                    for v in a[start+i+1:start+6]:
                        self.assertGreaterEqual((u[1]-v[1])**2+(u[2]-v[2])**2,(u[3]+v[3])**2)
        single=self.render("dots",{"series":[["Only",[-6,-6,-6]]]},320,"dark")
        self.assertEqual(single.locator(".va-dot").count(),3)

    def test_request_arrivals_and_scrubbing(self):
        cfg={"domain":[0,900],"focus":0,"step":10,
             "rows":[["Large",150,380,"Full"],["Last",650,790,"New"],["Small",40,640,"Draft"]]}
        for width in (320,820):
            p=self.render("requests",cfg,width)
            time=p.locator("input")
            def check(t,active,shown):
                time.fill(str(t))
                self.assertEqual(p.locator(".vp-async-stats dd").all_text_contents()[1:],[active,shown])
            check(0,"None","Empty")
            check(160,"Small · Large","Empty")
            check(380,"Small","Full")
            check(640,"None","Draft")
            p.get_by_role("button",name="Latest request only").click()
            check(640,"None","Full")
            check(650,"Last","Full")
            check(790,"None","New")
            check(150,"Small · Large","Empty")
            check(40,"Small","Empty")
            self.assertEqual(p.evaluate(self.metrics)["contrast"],[])
            self.assertLessEqual(p.evaluate(self.metrics)["width"],width+1)
        tied=self.render("requests",{"rows":[["A",1,5,"a"],["B",5,5,"b"]],"latest":True,"focus":5},320,"dark")
        self.assertEqual(tied.locator(".vp-async-stats dd").last.inner_text(),"b")
        self.assertEqual(tied.locator("[data-state=ignored]").count(),1)

    def test_form_and_picker_touch_and_focus(self):
        page = self.render("form", {"variants":["Basic","Details"],
            "fields":{"mode":{"label":"Mode","options":["Manual","Auto"]}}}, theme="dark")
        page.locator(".vf-form select").select_option(label="Auto")
        page.locator(".vf-switch button").last.tap()
        active = page.locator(".vf-toggles [aria-pressed=true]")
        self.assertEqual(active.inner_text(), "Auto")
        self.assertGreaterEqual(active.bounding_box()["height"], 44)
        page.locator(".vf-toggles button").first.press("Space")
        page.locator(".vf-switch button").first.tap()
        self.assertEqual(page.locator(".vf-form select").input_value(), "0")
        pick = self.render("pick", {"columns":["A","B"],"rows":[["Trip","Rail","Bus"],["Meal","Rice","Soup"]]})
        options = pick.locator(".vf-pick-item")
        options.first.tap()
        self.assertEqual(options.first.get_attribute("aria-pressed"), "true")
        self.assertTrue(pick.locator("[data-pick-confirm]").is_disabled())
        options.last.press("Enter")
        pick.locator("[data-pick-confirm]").tap()
        self.assertIn("Soup", pick.locator(".vf-pick-live").inner_text())
        pick.locator("[data-pick-reset]").tap()
        self.assertTrue(options.first.evaluate("e=>e===document.activeElement"))

    def test_precision_slider_nudges_entry_and_limits(self):
        pg = self.render("scene", '{controls:{n:["Weight",0,1,.8,.1," kg"]},draw(s,ui){ui.table(["kg"],[[s.n]])}}')
        less, more = pg.locator(".vf-nudge").first, pg.locator(".vf-nudge").last
        value, editor = pg.locator(".vf-reading"), pg.locator(".vf-entry")
        for el in (less,more,value):
            rect = el.bounding_box()
            self.assertGreaterEqual(min(rect["width"],rect["height"]),44)
        more.tap()
        self.assertEqual(value.inner_text(), "0.9 kg")
        more.press("Enter")
        self.assertTrue(more.is_disabled())
        self.assertTrue(more.evaluate("e=>e===document.activeElement"))
        less.tap()
        value.tap()
        for invalid in ("1.1","0.23",""):
            editor.fill(invalid)
            editor.press("Enter")
            self.assertEqual(editor.get_attribute("aria-invalid"), "true")
            self.assertIn("0.1",pg.locator(".vf-range-status").inner_text())
            self.assertEqual(pg.locator("tbody td").inner_text(), "0.9")
        editor.press("Escape")
        self.assertTrue(value.evaluate("e=>e===document.activeElement"))
        value.press("Enter")
        editor.fill("0")
        editor.press("Enter")
        self.assertTrue(less.is_disabled())
        self.assertEqual(pg.locator("tbody td").inner_text(), "0")
        value.tap()
        editor.fill("0.4")
        editor.press("Tab")
        self.assertEqual(pg.locator("input[type=range]").input_value(), "0.4")
        self.assertFalse(pg.evaluate(self.metrics)["clipped"])

    def test_coordinate_controls_fit_and_read_original_units(self):
        plane = self.render("plane", {"x":[-4,4],"y":[-4,4],"points":[[-3,2],[1,1]]})
        plane.locator(".vf-coordinate-inputs summary").tap()
        for width in (320,360,480,600,800):
            plane.set_viewport_size({"width":width,"height":720})
            self.assertTrue(plane.locator(".vf-slider").evaluate_all(
                "els=>els.length===4&&els.every(el=>el.scrollWidth<=el.clientWidth+1)"), width)
        crop = self.render("viewport", {"size":[600,420],"boxes":[["Box",150,100,300,200]],
                                        "ratios":["3:2"],"maxZoom":3})
        reading = crop.locator(".vf-pan .vf-reading:visible")
        self.assertEqual(reading.inner_text(), "y = 10")
        reading.tap()
        self.assertEqual(crop.locator(".vf-entry").input_value(), "10")
        crop.locator(".vf-entry").fill("12.5")
        crop.keyboard.press("Enter")
        self.assertEqual(reading.inner_text(), "y = 12.5")
        self.assertAlmostEqual(float(crop.locator("[data-frame]").get_attribute("y")), 12.5)
        crop.locator(".vf-center").tap()
        self.assertEqual(reading.inner_text(), "y = 10")

    def test_precision_slider_overnight_clock(self):
        pg = self.render("timeline", {"domain":["23:00","01:00"],"focus":"23:45","step":15,
                                      "rows":[["Shift",["23:30","00:30"]]]})
        pg.locator(".vf-nudge").last.tap()
        reading = pg.locator(".vf-reading")
        self.assertEqual(reading.inner_text(), "00:00")
        reading.tap()
        pg.locator(".vf-entry").fill("00:07")
        pg.keyboard.press("Enter")
        self.assertEqual(pg.locator(".vf-range-status").inner_text(), "23:00 – 01:00 · 15 min")
        pg.keyboard.press("Escape")
        for typed,expected in [("0030","00:30"),("23:15","23:15")]:
            reading.tap()
            pg.locator(".vf-entry").fill(typed)
            pg.keyboard.press("Enter")
            self.assertEqual(reading.inner_text(), expected)
            self.assertEqual(pg.locator("input[type=range]").get_attribute("aria-valuetext"), expected)
        midnight = self.render("timeline", {"domain":["23:00","00:00"],"step":15,
                                            "rows":[["Shift",["23:30","00:00"]]]})
        midnight.locator(".vf-reading").tap()
        midnight.locator(".vf-entry").fill("00:00")
        midnight.keyboard.press("Enter")
        self.assertEqual(midnight.locator("input[type=range]").input_value(), "1440")

    def test_slider_snapshot_keeps_current_reading(self):
        page = self.render("scene", '{controls:{n:["Copies",1,10,5,1]},draw(s,ui){ui.table(["Count"],[[s.n]])}}')
        slider = page.locator(".vf-slider input")
        self.assertGreaterEqual(slider.bounding_box()["height"], 44)
        slider.press("ArrowRight")
        page.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertFalse(slider.is_visible())
        self.assertEqual(page.locator(".vf-slider output").inner_text(), "6")
        self.assertIn("Copies", page.locator(".vf-slider").inner_text())
        self.assertEqual(page.locator("tbody td").inner_text(), "6")
        steps = self.render("steps", {"array":[1,3,6], "steps":[{"keep":"right"},{"keep":"at"}]})
        steps.locator(".vf-step-nav button").nth(1).tap()
        steps.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
        self.assertEqual(steps.locator(".vf-step-nav output").inner_text(), "2 / 2")
        self.assertEqual(steps.locator(".vf-step-nav button:visible").count(), 0)

    def test_queue_transitions_and_empty(self):
        page=self.render("queue",{"items":[0,"B","C"],"actions":["Call","Collect","Back"]})
        buttons=page.locator(".vo-footer button")
        def state(mark,now,items):
            self.assertEqual(page.locator(".vo-now").inner_text(),now)
            self.assertEqual(page.locator(".vo-list li").all_text_contents(),items or ["No one waiting"])
            self.assertEqual(buttons.evaluate_all("els=>els.map(el=>Number(!el.disabled)).join('')"),mark)
        state("100","None",["0","B","C"])
        buttons.nth(0).tap()
        state("011","0",["B","C"])
        buttons.nth(2).tap()
        state("100","None",["B","C","0"])
        for n,rest in [("B",["C","0"]),("C",["0"]),("0",[])]:
            buttons.nth(0).tap()
            state("011",n,rest)
            buttons.nth(1).tap()
        state("000","None",[])
        page=self.render("queue",{"items":["β"],"current":"α","reset":True},736,"dark")
        page.locator("[data-viz-probe=return]").click()
        self.assertEqual(page.locator(".vo-list li").all_text_contents(),["β","α"])
        page.locator("[data-viz-probe=queueReset]").click()
        self.assertEqual(page.locator(".vo-now").inner_text(),"α")

    def test_order_moves_across_midnight(self):
        for width in (320,820):
            page=self.render("order",{"start":"23:20","gap":5,
                 "items":[["Brief",10],["Record",25],["Review",15]]},width)
            rows=page.locator(".vo-entry")
            self.assertTrue(rows.first.locator("button").first.is_disabled())
            self.assertTrue(rows.last.locator("button").last.is_disabled())
            self.assertEqual(page.locator(".vo-time").all_text_contents(),
                ["23:20–23:30","23:30–23:35","23:35–00:00 (+1d)","00:00 (+1d)–00:05 (+1d)","00:05 (+1d)–00:20 (+1d)"])
            rows.nth(1).locator("button").first.click()
            self.assertEqual(rows.locator("strong").all_text_contents(),["Record","Brief","Review"])
            self.assertEqual(page.locator(".vo-time").first.inner_text(),"23:20–23:45")
            rows.nth(1).locator("button").last.click()
            self.assertEqual(rows.locator("strong").all_text_contents(),["Record","Review","Brief"])
            self.assertEqual(page.locator(".vo-time").last.inner_text(),"00:10 (+1d)–00:20 (+1d)")
            self.assertLessEqual(page.evaluate(self.metrics)["width"],width+1)
            self.assertFalse(page.evaluate(self.metrics)["contrast"])

    def test_dense_paper_and_currency(self):
        spec = """{draw(_,ui){
            const d=ui.paper(800,200);
            for(let i=0;i<5;i++)d.text(95+i*150,100,"Reading "+(i+1),{fill:"var(--muted)"});
            ui.bars({rows:[["One",12,"$"],["Two",-9,"£"]]})
        }}"""
        page = self.render("scene",spec)
        self.assertIn("$12",page.locator(".vf-groups").inner_text())
        self.assertIn("−£9",page.locator(".vf-groups").inner_text())
        self.assertEqual(page.locator(".vf-paper text").first.get_attribute("fill"), "var(--muted-foreground)")
        self.assertFalse(page.evaluate("""() => {
          const labels=[...document.querySelectorAll('.vf-paper text')].map(t=>t.getBoundingClientRect());
          return labels.some((a,i)=>labels.slice(i+1).some(b=>
            Math.min(a.right,b.right)-Math.max(a.left,b.left)>2 &&
            Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>2))
        }"""))

    def test_table_filter_sort_pagination(self):
        page = self.render("scene", """{draw(_,ui){ui.table(["Title","Type"],
            [["Zinc","B"],["Tin","A"],["Al","B"],["Gold","A"],["Titanium","A"]],
            {search:true,filters:true,sort:true,pageSize:2})}}""")
        table = page.locator("tbody tr")
        page.get_by_role("button", name="Next page").tap()
        self.assertIn("Al",table.first.inner_text())
        page.locator(".vf-find select").select_option("A")
        self.assertIn("Tin",table.first.inner_text())
        page.locator("input").fill("ti")
        self.assertEqual(table.count(), 2)
        self.assertFalse(page.locator(".vf-table-pages").is_visible())
        page.locator("th button").first.tap()
        self.assertIn("Tin",table.first.inner_text())
        page.locator("input").fill("missing")
        self.assertIn("No matches",table.inner_text())
        page.locator(".vf-find button").tap()
        self.assertTrue(page.locator(".vf-table-pages").is_visible())
        self.assertIn("Al",table.first.inner_text())

    def test_scene_actions_restore_only_touched_keys(self):
        p = self.render("scene", """{
          controls:{kind:['Group',['A','B'],0]}, initial:{n:0}, undo:true, reset:true,
          draw(s,ui){
            ui.stats([['Readout',s.n],['Group',s.kind],['Extra',s.extra??'none']]);
            ui.actions([['Add',{n:s.n+1,extra:'yes'},s.n>=2,'Counter'],['Subtract',{n:s.n-1},!s.n]])
          }
        }""")
        undo = p.locator('.vf-undo')
        add = p.locator('.vf-action-line button')
        self.assertTrue(undo.is_disabled())
        self.assertTrue(p.get_by_text("Subtract").is_disabled())
        add.tap()
        p.locator(".vf-switch button").last.tap()
        undo.press("Enter")
        self.assertEqual(p.locator("dd").all_inner_texts(), ["0","1","none"])
        self.assertTrue(undo.is_disabled())
        add.tap()
        add.tap()
        self.assertTrue(add.is_disabled())
        undo.tap()
        self.assertEqual(p.locator("dd").all_inner_texts(), ["1","1","yes"])
        self.assertTrue(undo.is_disabled())
        add.tap()
        p.locator('.vf-reset').tap()
        self.assertEqual(p.locator("dd").all_inner_texts(), ["0","0","none"])
        self.assertTrue(undo.is_disabled())

    def test_scene_exact_stops_and_restore(self):
        p = self.render("scene", """{
          controls:{t:['Frame',-2,10,0,2,'s'],u:['Size',0,1,0,.25]},
          play:{key:'t',interval:120,reverse:true},reset:true,undo:true,
          draw({t,u},ui){
            ui.stats([['Time',t+'s'],['Size',u]]);
            ui.actions([['Stop',{t:3}],['Fraction',{t:4.75}],['Large',{t:100}]])
          }
        }""",800)
        t=p.locator("input[type=range]").first
        read=lambda:p.locator("dd").first.inner_text()
        p.locator(".vf-play[data-direction='1']").click()
        p.get_by_text("Stop",exact=True).click()
        p.wait_for_timeout(200)
        self.assertEqual((read(),t.input_value(),t.get_attribute("aria-valuetext")),("3s","3","3s"))
        self.assertEqual(p.locator('.vf-play[aria-pressed=true]').count(),0)
        p.locator("input[type=range]").last.press("ArrowRight")
        self.assertEqual(t.input_value(),"3")
        p.get_by_text("Fraction",exact=True).click()
        self.assertEqual(t.input_value(),"4.75")
        p.locator(".vf-undo").click()
        self.assertEqual(t.input_value(),"3")
        t.press("ArrowRight")
        self.assertEqual((read(),t.get_attribute("step")),("4s","2"))
        p.get_by_text("Fraction",exact=True).click()
        t.press("ArrowLeft")
        self.assertEqual(read(),"4s")
        p.get_by_text("Large",exact=True).click()
        self.assertEqual(read(),"10s")
        p.get_by_text("Stop",exact=True).click()
        p.locator('.vf-reset').click()
        self.assertEqual((read(),t.get_attribute("step")),("0s","2"))

    def test_scene_constraints_sampled(self):
        from check_page import PROBE
        page=self.render("scene", """{
          controls:{t:['Frame',0,8,0,1]},play:{key:'t'},
          draw({t},ui){
            const d=ui.paper(240,150),radius=22+10*Math.sin(t*Math.PI/4)
            d.circle(60,75,radius);d.circle(130,75,40)
            ui.actions([['Start',{t:0}],['First contact',{t:2.5}]])
            ui.check({'clearance':radius+40<=70,'diameter':2*radius>0,'stop value':t!==2.5})
          }}""",800)
        probes=page.evaluate(PROBE)
        errors=[x['summary'] for x in probes if x.get('failure')]
        self.assertEqual(errors,['constraint · clearance · Frame=2','constraint · stop value · First contact=2.5'])
        self.assertFalse(page.locator('[data-viz-check]').count())

    def test_scene_fixed_example_warning(self):
        from check_page import PROBE
        for show in ("static","live","baseline"):
            page=self.render("scene", """{
              controls:{t:['Day',0,14,0,1,'s']},initial:{i:0},play:{key:'t'},
              draw({i,t},ui){
                const x=(i+1)*t, y=x+3;
                ui.paper(300,110).circle(20+x,60,10);
                ui.stats([['A',x+' cm'],['B',y+' cm']]);
                ui.choices(['Slow','Fast'],i,j=>ui.set({i:j,t:0}));
                ui.note(LINE)
              }}""".replace("LINE",{
                 "static":"'Range from 0 s to 14 s. At 7 s, A = 7.00 cm, B = 10 cm.'",
                 "live":"i?'At 7 s, A = 14 cm, B = 17.0 cm.':'At 7 s, A = 7 cm, B = 10 cm.'",
                 "baseline":"'At 7 s the limits are 90 cm and 10 cm.'"
              }[show]),800)
            warnings=[x['summary'] for x in page.evaluate(PROBE) if x.get('review')]
            self.assertEqual(len(warnings),int(show=='static'),(show,warnings))
            if warnings:self.assertIn('7cm → 14cm',warnings[0])

    def test_scene_panels_scale_and_readings(self):
        src = """{
          draw(s,ui){
            ui.panels([{title:'Left',x:18},{title:'Right',x:51}],(r,p)=>{
              const d=p.paper(140,92);
              d.rect(6,6,128,80);
              d.circle(r.x,24,8);
              d.dim(10,68,110,68,'100 units');
              d.dim(120,28,120,68,'40',{side:-1});
              p.note(r.title);
            });
            ui.plot({points:[[-3,7],[-1,2],[7,3.5]],xLabel:'x',yLabel:'y'});
            ui.plot({points:[[0,1],[0,2],[.01,null],[6,0]],xLabel:'t',yLabel:'p'});
          }
        }"""
        for width in [320,820]:
            p = self.render("scene", src, width, theme="dark" if width>320 else "light")
            boxes = [b.bounding_box() for b in p.locator(".vf-panel").all()]
            self.assertEqual(abs(boxes[0]['y']-boxes[1]['y']) < 4, width>320)
            self.assertAlmostEqual(boxes[0]['width'],boxes[1]['width'],delta=1)
            if width>320:
                self.assertAlmostEqual(boxes[1]['x']-boxes[0]['x']-boxes[0]['width'],18,delta=1)
            self.assertEqual(p.locator(".vf-split-panel").bounding_box()['width'],
                             p.locator(".vf-out").bounding_box()['width'])
            self.assertEqual(p.locator(".vf-paper text").all_text_contents(), ["100 units","40"]*2)
            series = p.locator(".vf-plot").first
            xs = series.locator("circle").evaluate_all("els=>els.map(e=>+e.getAttribute('cx'))")
            self.assertAlmostEqual((xs[1]-xs[0])/(xs[2]-xs[0]),.2)
            self.assertEqual(series.locator('path[data-series]').count(),0)
            self.assertEqual(series.locator('.vf-point-label').count(),3)
            self.assertEqual(series.locator('table').count(),0)
            table = p.locator(".vf-plot").last.locator("table")
            self.assertEqual(table.locator("tbody tr").count(),4)
            self.assertIn("N/A",table.inner_text())
            p.context.close()

    def test_scene_bar_rows_have_stable_indices(self):
        src = """{initial:{id:0},draw({id},ui){
           ui.bars({rows:[["Empty",null],["Small",3],["Large",8]],order:"desc",
             index:id,select:i=>ui.set({id:i})});
           ui.stats([["Index",id]]);
        }}"""
        p = self.render("scene",src)
        p.get_by_text("Large",exact=True).first.tap()
        self.assertEqual(p.locator("dd").inner_text(),"2")
        p.get_by_text("Small",exact=True).first.tap()
        self.assertEqual(p.locator("dd").inner_text(),"1")

    def test_longest_runs_by_distance_across_gaps(self):
        panel = dict(name="level", data=[20,19,20,17,16,17,20,18,20,None,19,18],
                     highlight="below",target=20)
        page = self.render("linked", {"x":[0,2,3,4,5,9,11,13,14,15,17,19],"maxGap":3,"panels":[panel]})
        self.assertEqual(page.locator(".vl-crossing").count(),7)
        self.assertEqual(page.locator(".vl-longest").count(),1)
        self.assertIn("17 – 19",page.locator(".vl-jump").inner_text())
        self.assertEqual(page.locator("[data-series=level]").get_attribute("d").count("M"),3)
        page.locator(".vl-jump").click()
        self.assertEqual(page.locator("select").input_value(),"10")
        page=self.render("linked", {"x":[0,2,3,7,9],"maxGap":2,"panels":[{"name":"a","data":[4,5,3,4,6],"target":3,"highlight":"above"}]})
        self.assertEqual(page.locator(".vl-crossing").count(),4)
        self.assertEqual(page.locator(".vl-jump").count(),2)
        self.assertEqual(page.locator(".vl-longest").count(),2)

    def test_rotation_cutouts_and_reverse_playback(self):
        page = self.render("scene", """{
            title:"Orientation", reset:true, controls:{t:["Turn",0,360,0,5,"°"]},
            play:{key:"t",reverse:true,interval:70},
            draw({t},ui){
                const d=ui.paper(360,260)
                d.turn(180,130,t,p=>{
                    p.cut(g=>g.circle(0,0,90,{fill:Viz.tone(0)}),g=>g.rect(-5,-30,30,60))
                    p.arc(0,0,105,-90,190,{stroke:Viz.tone(1)})
                    p.turn(45,0,90,q=>q.line(0,0,10,0))
                    p.circle(...p.polar(0,0,64,0),4,Viz.tone(1))
                })
                d.circle(30,20,10,Viz.tone(2))
            }}""")
        slider = page.locator("input[type=range]").first
        def angle(value):
            slider.evaluate("(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}))}", value)
        def position():
            return page.evaluate("""()=>{
                const s=document.querySelector('.vf-paper'),m=s.querySelector(':scope > g > circle')
                const p=new DOMPoint(m.cx.baseVal.value,m.cy.baseVal.value).matrixTransform(m.getScreenCTM())
                const v=p.matrixTransform(s.getScreenCTM().inverse())
                return [Math.round(v.x),Math.round(v.y)]
            }""")
        self.assertEqual(position(), [244,130])
        angle(90)
        self.assertEqual(position(), [180,194])
        self.assertEqual(page.locator(".vf-paper mask rect").count(),2)
        self.assertEqual(page.locator(".vf-paper > circle").count(),1)
        self.assertEqual(page.locator(".vf-paper g[mask]").count(),1)
        for direction in (1,-1):
            angle(180)
            play=page.locator(f'.vf-play[data-direction="{direction}"]')
            play.click()
            page.wait_for_function("d=>d*(+document.querySelector('input[type=range]').value-180)>0",arg=direction)
            play.click()
            value=slider.input_value()
            page.wait_for_timeout(160)
            self.assertEqual(slider.input_value(),value)
            page.locator(".vf-reset").click()
            self.assertEqual(slider.input_value(),"0")
        angle(5)
        page.locator('.vf-play[data-direction="-1"]').click()
        page.wait_for_function("()=>document.querySelector('input[type=range]').value==='0'")
        self.assertEqual(page.locator('.vf-play[aria-pressed=true]').count(),0)

    def test_png_companion_is_optional_and_uses_initial_state(self):
        import struct, subprocess
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "plot (1).html"
            html = ('<!doctype html><style>body{margin:0;height:180px}</style>'
                    '<button onclick="document.body.style.height=\'300px\'">Open</button>'
                    '<p>This is the initial chart. The browser test changes its height after loading.</p>')
            path.write_text(html, encoding="utf-8")
            def audit(*options):
                return subprocess.run([sys.executable, str(run.CHECK_PAGE), str(path), "--offline", *options],
                                      capture_output=True, text=True, timeout=45)
            test = "()=>{document.querySelector('button').click();return document.body.offsetHeight===300}"
            result = audit("--test", test)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(list(path.parent.glob("*.png")))
            path.with_suffix(".png").write_bytes(b"older image")
            result = audit("--png", "--test", test)
            self.assertEqual(result.returncode, 0, result.stderr)
            image = path.with_suffix(".png")
            self.assertEqual(struct.unpack(">II", image.read_bytes()[16:24]), (1600, 360))
            if os.name == "posix":
                import stat
                mask = os.umask(0)
                os.umask(mask)
                self.assertEqual(stat.S_IMODE(image.stat().st_mode), 0o666 & ~mask)
            self.assertIn(image.as_uri(), result.stdout)
            self.assertIn(path.as_uri(), result.stdout)
            self.assertFalse(path.with_name("plot (1)-2.png").exists())
            self.assertEqual(path.read_text(encoding="utf-8"), html)
            kept = image.read_bytes()
            result = audit("--png", "--test", "()=>false")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("FAIL", result.stderr)
            self.assertEqual(image.read_bytes(), kept)
            self.assertFalse(list(path.parent.glob("*.tmp")))

    def test_png_page_capture_and_bounds(self):
        import struct
        from types import SimpleNamespace
        from export_png import capture_page
        p=self.browser.new_page(viewport=dict(width=360,height=720),device_scale_factor=2)
        self.addCleanup(p.context.close)
        p.route("**/*",lambda route:route.abort())
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/"image.png"
            args=SimpleNamespace(out=out,width=360,scale=2)
            def reset(body):
                p.set_content('<!doctype html><style>body{margin:0}</style>'+body)
            for h in [118,920]:
                reset(f'<div style="height:{h}px">page</div>')
                capture_page(p,args,[])
                self.assertEqual(struct.unpack(">II",out.read_bytes()[16:24]),(720,2*h))
            for data,msg in [('<div style="height:9900px">item</div>',"too large"),
                             ('<div style="width:750px">item</div>',"overflows"),
                             ('<div hidden>off</div>',"no visible content")]:
                reset(data)
                previous=out.read_bytes()
                with self.assertRaisesRegex(SystemExit,msg):
                    capture_page(p,args,[])
                self.assertEqual(out.read_bytes(),previous)

    def test_visible_summary_markup(self):
        import render
        for text, warning in (("A < B and C > D", False), ("<b>literal</b>", True),
                              ("Read <b> literally", False), ("**styled**", True),
                              ("x**2 and y**2", False), ("<em data-x='1'>value</em>", True)):
            src = render.figure_source("bridge", '{start:0,changes:[["X",1]]}', summary=text)
            pg = self.open_page(render.render(src, "test", "en"), "bridge", 360)
            self.assertEqual(pg.locator(".vf-summary").text_content(), text)
            self.assertEqual(pg.evaluate(self.metrics)["summaryMarkup"], warning, text)

    def test_csv_summary_is_plain_text(self):
        import render
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/"input.csv"
            f.write_text("index,count,yes,total\n1,9,3,6\n2,8,0,7\n",encoding="utf-8")
            text="A < B · </script><em id=unsafe>line</em>\n"+("读数"*45)
            for options in [{"trend":True},{"points_only":True},{"matrix":True},{"rates":True},{}]:
                fragment=render.csv_view(f,None if options.get('rates') else ['index','count'],
                    "Title",options.get('trend',False),"en",source="Test file",summary=text,
                    **{k:v for k,v in options.items() if k!='trend'})
                self.assertEqual(fragment.count("</script>"),1)
                page=self.browser.new_page(viewport=dict(width=320,height=700),color_scheme="dark")
                self.addCleanup(page.context.close)
                page.route("**/*",lambda r:r.abort())
                page.set_default_timeout(2100)
                page.set_content(render.render(fragment,"Example","en"))
                self.assertEqual(page.locator(".vf-summary").text_content(),text)
                self.assertIn("Test file",page.locator(".vf-intro").inner_text())
                self.assertEqual(page.locator("#unsafe").count(),0)
                self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
                page.close()

    def test_rates_empty_zero_and_missing(self):
        page=self.render("rates",dict(data=[dict(i="A",j="B",part=0,n=0),dict(i="C",j="D",part=0,n=3)],
                                      row="i",col="j",ratio=["part","n"]))
        texts=page.locator("td").all_inner_texts()
        self.assertIn("0/0",texts[0])
        self.assertIn("Undefined",texts[0])
        self.assertIn("N/A",texts[1])
        self.assertIn("0.0%",texts[4])
        self.assertIn("0/3",texts[4])

    def test_trace_follows_a_point_and_gaps(self):
        page=self.render("scene", """{title:"Motion",controls:{t:["Time",0,30,10,1]},
        draw({t},ui){const d=ui.paper(360,210)
          const f=u=>[30+10*u,30+u*u/8]
          d.trace(f,0,t,{steps:12})
          d.circle(...f(t),5,Viz.tone(0))
          d.trace(u=>u===3?null:[30+u,120],5,1,{steps:4})
          window.brush=d
        }}""")
        value=page.locator('input[type=range]')
        for v in [7,25,1,0,30]:
            value.evaluate("(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}))}",v)
            detail=page.evaluate("""()=>{
             const root=document.querySelector('.vf-paper'), [t,g]=root.querySelectorAll('path')
             const p=t.getPointAtLength(t.getTotalLength()),c=root.querySelector('circle')
             return {offset:Math.hypot(p.x-c.cx.baseVal.value,p.y-c.cy.baseVal.value),
               gaps:(g.getAttribute('d').match(/M/g)||[]).length,len:g.getTotalLength()}
            }""")
            self.assertLess(detail["offset"],1e-5)
            self.assertEqual(detail["gaps"],2)
            self.assertAlmostEqual(detail["len"],2)
        result=page.evaluate("""()=>{
          const t=window.brush.trace;let n=0
          for(const fn of [()=>t(NaN,0,1),()=>t(x=>[x,0],0,100,{steps:9000}),
             ()=>t(x=>[x,NaN],0,1),()=>t(x=>[x],0,1)]){
            try{fn()}catch{n++}
          }
          return [n,t(x=>null,0,5)]
        }""")
        self.assertEqual(result,[4,None])

    def test_planar_constraints(self):
        page=self.render("scene", """{title:"Links",draw(state,ui){
            const d=ui.paper(300,180)
            window.geom=d
            const A=[45,130],B=[250,100],C=d.joint(A,140,B,110,-1)
            d.line(...A,...C)
            d.line(...B,...C)
            d.circle(...C,4,Viz.tone(0))
        }}""")
        report=page.evaluate("""()=>{
            const d=window.geom, dist=(a,b)=>Math.hypot(b[0]-a[0],b[1]-a[1])
            const A=[-31,72], failures=[]
            let count=0,max=0
            const test=(x,y)=>{++count;max=Math.max(max,Math.abs(x-y));if(!(Math.abs(x-y)<1e-8))failures.push([x,y])}
            const turn=(a)=>a*Math.PI/180
            for(const deg of [-231,-90,-11,0,39,100,179,243]){
              const B=d.polar(...A,100,deg)
              test(d.bearing(A,B,deg),deg)
              for(const side of [-1,1]){
                const P=d.joint(A,80,B,62,side)
                test(dist(P,A),80);test(dist(P,B),62)
                test(Math.sign((B[0]-A[0])*(P[1]-A[1])-(B[1]-A[1])*(P[0]-A[0])),side)
                const O=d.polar(...A,40,deg+90)
                const S=d.slide(A,50,O,deg,side)
                test(dist(S,A),50);test(dist(S,O),30)
                test(dist(S,d.polar(...O,30*side,deg)),0)
                test(dist(d.slide(A,40,O,deg,side),O),0)
                test(dist(d.joint(A,30,B,70,side),d.polar(...A,30,deg)),0)
              }
              for(const phase of [-780,-177,-60,-26,-5,0,5,26,60,177,780]){
                const {p,offset,limit,reach,tangent,near}=d.sweep(A,50,B,phase)
                test(dist(p,A),50);test(dist(p,B),reach)
                test(dist(p,d.polar(...B,reach,deg+180+offset)),0)
                test(tangent,Math.sqrt(7500));test(limit,30)
                test(Number(near),Number(Math.cos(turn(phase))>=.5-1e-12))
                test(d.sweep(A,50,B,-phase).offset,-offset)
              }
            }
            let rejected=0
            for(const fn of [()=>d.slide(A,-3,A,10),()=>d.joint(A,4,[2,3],3,0),
                ()=>d.bearing(A,[NaN,0]),()=>d.sweep([0,0],10,[10,0],0)]){
                try{fn()}catch{rejected++}
            }
            const empty=[d.joint(A,10,A,10),d.joint(A,3,[0,0],4),d.joint(A,10,[-30,72],1),
                         d.bearing(A,A),d.slide(A,2,[5,11],10)]
            return {failures:failures.slice(0,5),max,count,rejected,empty}
        }""")
        self.assertFalse(report["failures"],report)
        self.assertGreater(report["count"],700)
        self.assertEqual(report["rejected"],4)
        self.assertEqual(report["empty"],[None]*5)

    def test_verify_interior_pose(self):
        from check_page import PROBE
        page=self.render("scene", """{title:"Interior",controls:{a:["X",0,3,1],b:["Y",0,3,1],t:["Time",0,80,0,1]},
            play:{key:"t",reverse:true},draw({t},ui){
              const d=ui.paper(320,180)
              d.cut(p=>p.circle(160,90,65,Viz.tone(0)),p=>p.circle(160,90,29))
              if(t===30)d.svg.querySelector("g").setAttribute("transform","translate(NaN 0)")
            }}""",800)
        probes=page.evaluate(PROBE)
        notes=[x["summary"] for x in probes if x.get("failure")]
        self.assertEqual(len(notes),1,notes)
        self.assertIn("Time=30",notes[0])
        self.assertEqual(page.locator('input[data-viz-motion]').input_value(),"0")
        page.evaluate("() => document.querySelector('input[data-viz-motion]').max=10")
        clean=page.evaluate(PROBE)
        self.assertFalse(any(x.get('failure') for x in clean))
        self.assertTrue(any(x.get("advice") and "繪圖內容" in x["summary"] for x in clean),clean)

    def test_scene_layers_use_their_own_paper(self):
        source = """{draw(s,ui){
          const spec = {size:[80,60],layers:[['rect',4,2,25,20,{fill:'#254870'}]]};
          ui.layers(spec);
          ui.panels(['A','B'],(x,p)=>{const {layers}=p; layers(spec)});
        }}"""
        p = self.render("scene", source, 784)
        self.assertEqual(p.locator("svg.vf-paper rect").count(), 3)
        self.assertEqual(p.locator(".vf-panel svg.vf-paper rect").count(), 2)
        self.assertTrue(p.evaluate("""()=>[...document.querySelectorAll('.vf-panel svg')]
            .every(el=>el.getBoundingClientRect().width<=el.parentNode.clientWidth+1)"""))

    def test_scene_stat_panels_with_short_labels(self):
        p=self.render("scene","""{draw(s,ui){
          ui.panels(["v","w"],(_,p)=>p.stats([["A",2],["B",3]]));
          const d=ui.paper(120,30);d.rect(5,5,110,20,{stroke:"var(--ink)"});
        }}""",814)
        cells=p.locator(".vf-panel")
        left,right=(cells.nth(i).bounding_box() for i in [0,1])
        self.assertGreater(left["width"],350)
        self.assertAlmostEqual(right["x"]-left["x"]-left["width"],18,delta=0.5)
        self.assertNotEqual(p.locator(".vf-paper rect").evaluate("e=>getComputedStyle(e).stroke"),'none')

if __name__ == "__main__":
    unittest.main()
