import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import han_laser as hl  # noqa: E402
from store import Store  # noqa: E402


def product(pid, prefix, **kw):
    # รูปแบบทดสอบแบบสั้น (ใช้แค่ {aaa}); รูปแบบจริง AAAFFFPPP+ปีสัปดาห์ ทดสอบแยกด้านล่าง
    d = {"name": pid.title(), "assembler_code": prefix, "fabrication_code": "X", "part_code": "X",
         "serial_format": "{aaa}{date:%y%m}{seq:04d}", "seq_reset": "monthly",
         "template": f"{pid}.hs", "serial_txt": f"out/serial_{pid}.txt", "seq_max": 20}
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.write_cfg({"last_product": "ceramic_box",
                        "products": {"ceramic_box": product("ceramic_box", "CB"),
                                     "lid": product("lid", "LD")}})
        self.day1 = datetime(2026, 11, 10, 9, 0, 0)

    def write_cfg(self, raw):
        (self.dir / "config.json").write_text(json.dumps(raw), encoding="utf-8")
        self.app = hl.AppConfig.load(self.dir / "config.json")

    def tearDown(self):
        self.tmp.cleanup()

    def txt(self, pid):
        return (self.dir / f"out/serial_{pid}.txt").read_bytes().decode()

    def gen(self, count, pid=None, lot="", now=None):
        return hl.generate(self.app, pid, count, lot, part_no="PN1", now=now or self.day1)


class GenerateTest(Base):
    def test_one_serial_per_line_crlf(self):
        b = self.gen(3, lot="LOT1")
        self.assertEqual(b.serials, ["CB26110001", "CB26110002", "CB26110003"])
        self.assertEqual(self.txt("ceramic_box"), "CB26110001\r\nCB26110002\r\nCB26110003\r\n")

    def test_products_have_separate_sequence_and_file(self):
        self.gen(2, "ceramic_box")
        b = self.gen(2, "lid")
        self.assertEqual(b.serials, ["LD26110001", "LD26110002"])
        self.assertEqual(self.txt("ceramic_box"), "CB26110001\r\nCB26110002\r\n")
        self.assertEqual(self.gen(1, "ceramic_box").serials, ["CB26110003"])

    def test_default_product_is_last_product(self):
        self.assertTrue(self.gen(1).serials[0].startswith("CB"))

    def test_continues_and_archives_previous(self):
        self.gen(2)
        b = self.gen(2, now=self.day1.replace(hour=10))
        self.assertEqual(b.serials, ["CB26110003", "CB26110004"])
        self.assertEqual(len(list((self.dir / "data/archive").iterdir())), 1)

    def test_monthly(self):
        self.gen(2)
        self.assertEqual(self.gen(1, now=datetime(2026, 11, 30, 23)).serials, ["CB26110003"])
        self.assertEqual(self.gen(1, now=datetime(2026, 12, 1, 8)).serials, ["CB26120001"])

    def test_daily_reset(self):
        p = self.app.products["ceramic_box"]
        p.seq_reset, p.serial_format = "daily", "{aaa}{date:%y%m%d}{seq:04d}"
        self.gen(2)
        self.assertEqual(self.gen(1, now=datetime(2026, 11, 11, 8)).serials, ["CB2611110001"])

    def test_mismatched_reset_caught_as_duplicate(self):
        self.app.products["ceramic_box"].serial_format = "{aaa}{seq:04d}"
        self.gen(2)
        with self.assertRaises(ValueError):
            self.gen(1, now=datetime(2026, 12, 1, 8))

    def test_seq_max_rejected_and_nothing_written(self):
        with self.assertRaises(ValueError):
            self.gen(21)
        self.assertFalse((self.dir / "out/serial_ceramic_box.txt").exists())
        with hl.open_store(self.app) as s:
            self.assertEqual(s.list_batches(), [])

    def test_txt_write_failure_rolls_back(self):
        with mock.patch.object(hl, "atomic_write_text", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.gen(3)
        with hl.open_store(self.app) as s:
            self.assertEqual(s.list_batches(), [])
            self.assertIsNone(s.last_seq("ceramic_box", "2026-11"))
        self.assertEqual(self.gen(1).serials, ["CB26110001"])

    def test_missing_txt_dir_outside_project_rejected(self):
        self.app.products["lid"].serial_txt = str(self.dir.parent / "no_such_dir_xyz" / "s.txt")
        with self.assertRaises(ValueError) as cm:
            self.gen(1, "lid")
        self.assertIn("Settings", str(cm.exception))
        with hl.open_store(self.app) as s:
            self.assertEqual(s.list_batches(), [])

    def test_txt_dir_inside_project_created(self):
        self.app.products["lid"].serial_txt = "serial/deep/s.txt"
        self.gen(1, "lid")
        self.assertTrue((self.dir / "serial/deep/s.txt").exists())

    def test_preview_does_not_write(self):
        self.assertEqual(hl.preview(self.app, "lid", 2, now=self.day1), ["LD26110001", "LD26110002"])
        self.assertEqual(self.gen(1, "lid").serials, ["LD26110001"])

    def test_history_in_db(self):
        b = self.gen(2, "lid", lot="LOT9")
        with hl.open_store(self.app) as s:
            rows = s.list_batches()
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]["product"], rows[0]["lot"], rows[0]["first_serial"],
                              rows[0]["last_serial"], rows[0]["count"]),
                             ("lid", "LOT9", "LD26110001", "LD26110002", 2))
            self.assertEqual(s.serials_of(b.id), ["LD26110001", "LD26110002"])
            self.assertEqual(len(s.list_batches(lot_like="OT9")), 1)
            self.assertEqual(len(s.list_batches(product="ceramic_box")), 0)


class LaunchTest(Base):
    def setUp(self):
        super().setUp()
        (self.dir / "ceramic_box.hs").write_text("x")
        self.exe = self.dir / "HANS" / "HLM.exe"
        self.exe.parent.mkdir()
        self.exe.write_text("x")

    def test_default_opens_through_explorer(self):
        with mock.patch.object(hl, "associated_exe", return_value=str(self.exe)), \
             mock.patch.object(hl, "is_running", return_value=False), \
             mock.patch.object(hl.subprocess, "Popen") as popen:
            hl.launch(self.app, "ceramic_box")
        args, kw = popen.call_args
        self.assertEqual(args[0], ["explorer.exe", str((self.dir / "ceramic_box.hs").resolve())])
        self.assertNotIn("cwd", kw)

    def test_explorer_mode_works_without_known_exe(self):
        with mock.patch.object(hl, "associated_exe", return_value=None), \
             mock.patch.object(hl.subprocess, "Popen") as popen:
            hl.launch(self.app, "ceramic_box")
        popen.assert_called_once()

    def test_bad_launch_mode(self):
        self.app.products["ceramic_box"].launch_mode = "x"
        with self.assertRaises(ValueError):
            hl.launch(self.app, "ceramic_box")

    def test_direct_uses_associated_exe_with_exe_folder_as_cwd(self):
        self.app.products["ceramic_box"].launch_mode = "direct"
        with mock.patch.object(hl, "associated_exe", return_value=str(self.exe)), \
             mock.patch.object(hl, "is_running", return_value=False), \
             mock.patch.object(hl.subprocess, "Popen") as popen:
            hl.launch(self.app, "ceramic_box")
        args, kw = popen.call_args
        self.assertEqual(args[0], [str(self.exe), str((self.dir / "ceramic_box.hs").resolve())])
        self.assertEqual(kw["cwd"], str(self.exe.parent))

    def test_refuses_when_already_running(self):
        self.app.products["ceramic_box"].marking_exe = str(self.exe)
        with mock.patch.object(hl, "is_running", return_value=True), \
             mock.patch.object(hl.subprocess, "Popen") as popen:
            with self.assertRaises(OSError):
                hl.launch(self.app, "ceramic_box")
        popen.assert_not_called()

    def test_direct_no_exe_found(self):
        self.app.products["ceramic_box"].launch_mode = "direct"
        with mock.patch.object(hl, "associated_exe", return_value=None):
            with self.assertRaises(OSError):
                hl.launch(self.app, "ceramic_box")


class ConfigTest(Base):
    def test_unknown_key(self):
        with self.assertRaises(ValueError):
            self.write_cfg({"products": {"x": product("x", "X", typo=1)}})

    def test_needs_seq_in_format(self):
        with self.assertRaises(ValueError):
            self.write_cfg({"products": {"x": product("x", "X", serial_format="{aaa}")}})

    def test_bad_format(self):
        with self.assertRaises(ValueError):
            self.write_cfg({"products": {"x": product("x", "X", serial_format="{seq:04d}{nope}")}})

    def test_same_txt_rejected(self):
        with self.assertRaises(ValueError):
            self.write_cfg({"products": {"a": product("a", "A", serial_txt="s.txt"),
                                         "b": product("b", "B", serial_txt="s.txt")}})

    def test_lists_must_be_strings(self):
        with self.assertRaises(ValueError):
            self.write_cfg({"operators": ["ok", ""], "products": {"a": product("a", "A")}})

    def test_removed_keys_rejected(self):
        for key, value in (("workorders", []), ("workorder_pn", {})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.write_cfg({key: value, "products": {"a": product("a", "A")}})

    def test_bad_encoding(self):
        with self.assertRaises(ValueError):
            self.write_cfg({"txt_encoding": "nope", "products": {"a": product("a", "A")}})

    def test_save_roundtrip_keeps_relative_paths(self):
        self.app.products["lid"].part_code = "LID"
        self.app.save()
        raw = json.loads((self.dir / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["products"]["lid"]["serial_txt"], "out/serial_lid.txt")
        self.assertNotIn("id", raw["products"]["lid"])
        again = hl.AppConfig.load(self.dir / "config.json")
        self.assertEqual(again.products["lid"].part_code, "LID")
        self.assertEqual(again.to_dict(), self.app.to_dict())

    def test_example_config_is_valid(self):
        shutil.copy(ROOT / "config.example.json", self.dir / "ex.json")
        app = hl.AppConfig.load(self.dir / "ex.json")
        self.assertEqual(set(app.products), {"ceramic_box", "lid"})
        self.assertEqual(hl.preview(app, "ceramic_box", 1, now=self.day1), ["3853830D3264600001"])

    def test_code_fields_validated_and_default_regex(self):
        shutil.copy(ROOT / "config.example.json", self.dir / "ex.json")
        app = hl.AppConfig.load(self.dir / "ex.json")
        self.assertEqual(hl.default_serial_regex(app), "^(?:3853830D3|385383LID)")
        for field in ("assembler_code", "fabrication_code", "part_code"):
            for bad in ("", "a b", "ก"):
                p = app.products["ceramic_box"]
                old = getattr(p, field)
                setattr(p, field, bad)
                with self.assertRaises(ValueError):
                    p.validate()
                setattr(p, field, old)

    def test_changing_part_code_restarts_part_id(self):
        shutil.copy(ROOT / "config.example.json", self.dir / "ex.json")
        app = hl.AppConfig.load(self.dir / "ex.json")
        p = app.products["ceramic_box"]
        gen = lambda n: hl.generate(app, "ceramic_box", n, "WO1", part_no="PN1", now=self.day1).serials  # noqa: E731
        self.assertEqual(gen(2)[-1], "3853830D3264600002")
        p.part_code = "0D4"
        self.assertEqual(gen(1), ["3853830D4264600001"])      # P/N ใหม่ เริ่ม 00001
        p.part_code = "0D3"
        self.assertEqual(gen(1), ["3853830D3264600003"])      # กลับมา P/N เดิม นับต่อ
        p.part_code = "0D"
        with self.assertRaises(ValueError):
            p.validate()                                      # ต้องยาว 3 ตัว

    def test_sample_reply_shapes_parse(self):
        # รูปแบบตอบกลับจริงของ FITS (ข้อมูลสังเคราะห์): รายการไม่มี ':' ต้องไม่หาย
        self.assertEqual(hl.parse_workorders("parameter:WO-A,WO-B,WO-C#1"), ["WO-A", "WO-B", "WO-C#1"])
        self.assertEqual(hl.parse_part_numbers([{"part_no": " PN-1 "}, {"part_no": "PN-1"}, {"part_no": ""}]), ["PN-1"])

    def test_old_prefix_config_rejected_clearly(self):
        with self.assertRaises(ValueError) as cm:
            self.write_cfg({"products": {"x": {**product("x", "X"), "prefix": "X"}}})
        self.assertIn("prefix", str(cm.exception))

    def test_ceramic_box_iso_weeks_and_continuous_part_id(self):
        shutil.copy(ROOT / "config.example.json", self.dir / "ex.json")
        app = hl.AppConfig.load(self.dir / "ex.json")
        for day, expected in [
            (datetime(2026, 12, 31), "3853830D3265300001"),
            (datetime(2027, 1, 1), "3853830D3265300002"),
            (datetime(2027, 1, 4), "3853830D3270100003"),
        ]:
            serial, = hl.generate(app, "ceramic_box", 1, "WO1", part_no="PN1", now=day).serials
            self.assertEqual(len(serial), 18)
            self.assertEqual(serial, expected)


class CameraConfigTest(Base):
    def test_defaults_and_roundtrip(self):
        self.assertEqual(self.app.input_mode, "usb")
        self.assertEqual(self.app.camera.index, "auto")
        self.app.input_mode = "camera"
        self.app.camera.index = "1"
        self.app.camera.serial_regex = r"^CB\d{8}$"
        self.app.save()
        app = hl.AppConfig.load(self.dir / "config.json")
        self.assertEqual((app.input_mode, app.camera.index, app.camera.serial_regex),
                         ("camera", "1", r"^CB\d{8}$"))

    def test_invalid_values(self):
        for attr, value in (("serial_regex", "(CB"), ("index", "cam1")):
            app = hl.AppConfig.load(self.dir / "config.json")
            setattr(app.camera, attr, value)
            with self.assertRaises(ValueError):
                app.validate()
        app = hl.AppConfig.load(self.dir / "config.json")
        app.input_mode = "wifi"
        with self.assertRaises(ValueError):
            app.validate()

    def test_default_regex_from_prefixes(self):
        self.assertEqual(hl.default_serial_regex(self.app), "^(?:CBXX|LDXX)")

    def test_pick_serial(self):
        self.app.camera.serial_regex = "^(?:CB|LD)"
        pat = hl.serial_pattern(self.app)
        codes = ["384008262264500007", "CBYYMM0034"]          # ชิ้นงานจริงมี 2 code
        self.assertEqual(hl.pick_serial(pat, codes), "CBYYMM0034")
        self.assertEqual(hl.pick_serial(pat, ["cb2611 0001\r\n"]), "CB26110001")
        self.assertIsNone(hl.pick_serial(pat, ["384008262264500007"]))
        self.assertIsNone(hl.pick_serial(pat, []))
        self.app.camera.serial_regex = r"^\d{18}$"             # ตั้งเองชนะค่าอัตโนมัติ
        self.assertEqual(hl.pick_serial(hl.serial_pattern(self.app), codes), "384008262264500007")


class ResolveCameraTest(unittest.TestCase):
    def setUp(self):
        try:
            import dm_reader
        except Exception:  # noqa: BLE001
            self.skipTest("ไม่ได้ติดตั้ง package ของกล้อง")
        self.dm = dm_reader
        D = dm_reader.CameraDevice
        self.devs = [D(0, "Integrated Camera", "p0"), D(1, "Dino-Lite Edge", "P1"), D(2, "Dino-Lite Edge", "p2")]

    def test_device_path_first(self):
        r = self.dm.resolve_camera
        self.assertEqual(r("auto", "p2", self.devs), (2, "Dino-Lite Edge"))
        self.assertEqual(r("0", "p1", self.devs), (1, "Dino-Lite Edge"))       # ไม่สนตัวพิมพ์
        idx, msg = r("auto", "p9", self.devs)                                   # ไม่เจอ: ไม่เปิดตัวอื่นแทน
        self.assertIsNone(idx)
        self.assertIn("ไม่พบกล้อง", msg)
        self.assertIsNone(r("1", "p1", [])[0])

    def test_auto_and_index(self):
        r = self.dm.resolve_camera
        self.assertEqual(r("auto", "", self.devs), (1, "Dino-Lite Edge"))
        self.assertIsNone(r("auto", "", self.devs[:1])[0])
        self.assertEqual(r("2", "", self.devs), (2, "Dino-Lite Edge"))
        self.assertEqual(r("5", "", []), (5, "index 5"))


class PasswordTest(Base):
    def test_hash_and_verify(self):
        h = hl.hash_password("1234")
        self.assertNotIn("1234", h)
        self.assertTrue(hl.verify_password("1234", h))
        self.assertFalse(hl.verify_password("12345", h))
        self.assertFalse(hl.verify_password("1234", ""))
        self.assertFalse(hl.verify_password("1234", "garbage"))
        self.assertNotEqual(h, hl.hash_password("1234"))  # salt ต่างกัน

    def test_saved_in_config(self):
        self.app.engineer_password = hl.hash_password("abcd")
        self.app.save()
        again = hl.AppConfig.load(self.dir / "config.json")
        self.assertTrue(hl.verify_password("abcd", again.engineer_password))


class VerifyTest(Base):
    def setUp(self):
        super().setUp()
        self.store = hl.open_store(self.app)
        hl.generate(self.app, "ceramic_box", 3, "WO1", part_no="PN1", now=self.day1, store=self.store)
        hl.generate(self.app, "lid", 2, "WO2", part_no="PN1", now=self.day1, store=self.store)

    def tearDown(self):
        self.store.close()
        super().tearDown()

    def v(self, code, wo="WO1"):
        return hl.verify(self.store, code, "EN01", "A", wo, part_no="PN1", now=self.day1, iqr="IQR9")

    def test_pass(self):
        r = self.v("CB26110001")
        self.assertTrue(r.ok)
        self.assertEqual((r.serial, r.product, r.reason), ("CB26110001", "ceramic_box", ""))

    def test_scanner_whitespace_and_case(self):
        self.assertTrue(self.v("  cb26110002\r\n").ok)

    def test_not_found(self):
        r = self.v("CB26119999")
        self.assertEqual((r.ok, r.reason), (False, "NOT_FOUND"))

    def test_batch_part_and_wrong_selection(self):
        self.assertEqual(self.store.list_batches()[0]["part_no"], "PN1")
        self.assertEqual(self.store.serial_info("CB26110001")["part_no"], "PN1")
        result = hl.verify(self.store, "CB26110001", "E", "A", "WO1", "PN2")
        self.assertEqual(result.reason, "WRONG_PART_NO")
        self.assertEqual(self.store.verification(result.id)["part_no"], "PN2")
        with self.assertRaises(ValueError):
            hl.generate(self.app, "ceramic_box", 1, "WO1", "  ", store=self.store)

    def test_wrong_workorder(self):
        r = self.v("LD26110001", wo="WO1")
        self.assertEqual((r.ok, r.reason), (False, "WRONG_WORKORDER"))
        self.assertIn("WO2", r.message)

    def test_duplicate_after_pass_only(self):
        self.v("CB26110003", wo="WO2")              # FAIL ไม่นับเป็นซ้ำ
        self.assertTrue(self.v("CB26110003").ok)
        r = self.v("CB26110003")
        self.assertEqual((r.ok, r.reason), (False, "DUPLICATE"))
        self.assertIn("EN01", r.message)

    def test_everything_logged_and_stats(self):
        self.v("CB26110001")
        self.v("CB26110001")
        self.v("XXX")
        rows = self.store.list_verifications("WO1")
        self.assertEqual([r["result"] for r in rows], ["FAIL", "FAIL", "PASS"])
        self.assertEqual(rows[0]["raw_code"], "XXX")
        self.assertEqual(rows[2]["iqr"], "IQR9")
        self.assertEqual(self.store.workorder_stats("WO1"), {"generated": 3, "passed": 1, "failed": 2})

    def test_empty_not_logged(self):
        self.assertEqual(self.v("   ").reason, "EMPTY")
        self.assertEqual(self.store.list_verifications(), [])

    def test_requires_selection(self):
        with self.assertRaises(ValueError):
            hl.verify(self.store, "CB26110001", "", "A", "WO1")


class FitsCoreTest(Base):
    def setUp(self):
        super().setUp()
        self.app.fits = hl.FitsSettings(enabled=True, model="M", operation="OP",
                                        parameters=[["Unit S/N", "serial"], ["WO PN", "wo_pn"]])

    def test_validate(self):
        self.app.fits.parameters = [["X", "nope"]]
        with self.assertRaises(ValueError):
            self.app.validate()
        self.app.fits.parameters = []
        with self.assertRaises(ValueError):
            self.app.validate()
        self.app.fits.enabled = False
        self.app.validate()

    def test_roundtrip(self):
        self.app.fits.pn_query = "demo_parts"
        self.app.fits.wo_query = "demo_orders"
        self.app.save()
        again = hl.AppConfig.load(self.dir / "config.json")
        self.assertEqual(again.fits, self.app.fits)

    def test_cli_requires_production_lists(self):
        from unittest.mock import Mock, patch
        fs = self.app.fits
        fs.pn_query, fs.wo_query = "demo_parts", "demo_orders"
        self.app.save()
        args = ["-c", str(self.dir / "config.json"), "generate", "-n", "1",
                "--part-no", "PN1", "--lot", "WO2"]
        client = Mock()
        client.query_table.return_value = Mock(ok=True, rows=[{"part_no": "PN1"}])
        client.query.return_value = Mock(ok=True, message="parameter:WO1,WO2")
        with patch.object(hl, "make_fits_client", return_value=client) as factory, patch("builtins.print"):
            self.assertEqual(hl.main(args), 0)
            self.assertFalse(factory.call_args.kwargs["test"])
            client.query_table.assert_called_once_with("M", "-", "M", "demo_parts", ",")
            client.query.assert_called_once_with("M", "-", "PN1", "demo_orders", ",")
            client.query.side_effect = OSError("offline")
            self.assertEqual(hl.main(args), 1)
        with hl.open_store(self.app) as store:
            self.assertEqual(len(store.list_batches()), 1)

    def test_parse_lists(self):
        self.assertEqual(hl.parse_part_numbers([{"part_no": " B "}, {}, {"part_no": None},
                                                {"part_no": "A"}, {"part_no": "B"}]), ["B", "A"])
        self.assertEqual(hl.parse_workorders(" Parameter: Batch#3,Batch#4, TEST-009, ,"),
                         ["Batch#3", "Batch#4", "TEST-009"])
        self.assertEqual(hl.parse_workorders("A| B", "|"), ["A", "B"])
        self.assertEqual(hl.parse_workorders("parameter: ,"), [])
        self.assertEqual(hl.parse_part_numbers([]), [])

    def test_list_failures(self):
        from unittest.mock import Mock
        client = Mock()
        client.query.return_value = Mock(ok=False, message="denied")
        result = hl.fits_fetch_workorders(client, self.app, "PN1")
        self.assertFalse(result.ok)
        self.assertIn("denied", result.message)
        client.query_table.return_value = Mock(ok=True, rows=[])
        self.assertFalse(hl.fits_fetch_part_numbers(client, self.app).ok)
        client.query.side_effect = OSError("offline")
        self.assertIn("offline", hl.fits_fetch_workorders(client, self.app, "PN1").message)

    def test_log_values_need_wo_pn(self):
        with self.assertRaises(hl.FitsSetupError):
            hl.fits_log_values(self.app, {"serial": "S1", "workorder": "WO1"})
        self.assertEqual(hl.fits_log_values(self.app, {"serial": "S1", "wo_pn": "PN1"}),
                         (["Unit S/N", "WO PN"], ["S1", "PN1"]))

    def test_constant_values(self):
        self.app.fits.parameters = [["Result", "result"], ["Failure code", "NA"], ["Remark", "-"],
                                    ["Empty", "blank"]]
        self.app.validate()
        self.assertEqual(hl.fits_log_values(self.app, {"result": "PASS"}),
                         (["Result", "Failure code", "Remark", "Empty"], ["PASS", "NA", "-", ""]))

    def test_value_with_separator_rejected(self):
        with self.assertRaises(hl.FitsSetupError):
            hl.fits_log_values(self.app, {"serial": "S1", "wo_pn": "P,N"})

    def test_client_from_env(self):
        env = {"FITS_URL": "https://prod.example/svc", "FITS_PROJECT_ID": "1", "FITS_USER": "u",
               "FITS_PASSWORD": "p", "FITS_REVISION": "2"}
        try:
            import fits_client
        except ImportError:
            from vendor import fits_client
        c = hl.make_fits_client(self.app, False, environ=env)
        self.assertEqual(c.config.url, "https://prod.example/svc")
        t = hl.make_fits_client(self.app, True, environ=env)
        self.assertEqual(t.config.url, fits_client.TEST_URL)
        t2 = hl.make_fits_client(self.app, True, environ=dict(env, FITS_TEST_URL="https://t.example",
                                                              FITS_TEST_USER="tu"))
        self.assertEqual((t2.config.url, t2.config.user_name, t2.config.project_id),
                         ("https://t.example", "tu", "1"))
        with self.assertRaises(hl.FitsSetupError) as cm:
            hl.make_fits_client(self.app, False, environ={"FITS_URL": "x"})
        self.assertIn("FITS_PASSWORD", str(cm.exception))
        self.assertNotIn("p", [str(cm.exception)])

    def test_env_status_never_returns_values(self):
        st = hl.fits_env_status(False, environ={"FITS_URL": "secret-url"})
        self.assertEqual(st[0], ("FITS_URL", True))
        self.assertNotIn("secret-url", repr(st))

    def test_send_outcomes(self):
        class C:
            def __init__(s, hs=True, lg=True, err=None):
                s.hs, s.lg, s.err, s.calls = hs, lg, err, []

            def handshake(s, *a):
                s.calls.append("hs")
                if s.err == "hs":
                    raise TimeoutError("t/o")
                return type("R", (), {"ok": s.hs, "message": "m"})

            def log(s, *a):
                s.calls.append("log")
                if s.err == "log":
                    raise OSError("down")
                return type("R", (), {"ok": s.lg, "message": "m"})
        fs = self.app.fits
        o = hl.fits_send(C(), fs, "S", ["a"], ["b"])
        self.assertEqual((o.ok, o.handshake, o.log, o.reason), (True, "OK", "OK", ""))
        o = hl.fits_send(C(hs=False), fs, "S", ["a"], ["b"])
        self.assertEqual((o.ok, o.handshake, o.log, o.reason), (False, "NG", "", "FITS_HANDSHAKE"))
        o = hl.fits_send(C(lg=False), fs, "S", ["a"], ["b"])
        self.assertEqual((o.handshake, o.log, o.reason), ("OK", "NG", "FITS_LOG"))
        o = hl.fits_send(C(err="hs"), fs, "S", ["a"], ["b"])
        self.assertEqual((o.handshake, o.log, o.reason), ("ERROR", "", "FITS_ERROR"))
        c = C(err="log")
        o = hl.fits_send(c, fs, "S", ["a"], ["b"], skip_handshake=True)
        self.assertEqual((o.handshake, o.log, o.reason, c.calls), ("OK", "ERROR", "FITS_ERROR", ["log"]))

    def test_pending_finish_and_retry_rules(self):
        with hl.open_store(self.app) as s:
            hl.generate(self.app, "ceramic_box", 2, "WO1", part_no="PN1", now=self.day1, store=s)
            r = hl.verify(s, "CB26110001", "E", "A", "WO1", part_no="PN1", now=self.day1, pending=True)
            self.assertTrue(r.pending and not r.ok)
            self.assertEqual(s.verification(r.id)["result"], "PENDING")
            # PENDING ยังไม่นับว่าผ่าน -> ไม่ซ้ำ
            self.assertIsNone(s.first_pass("CB26110001"))
            hl.finish_fits(s, r.id, hl.FitsOutcome(False, "OK", "ERROR", "down", "FITS_ERROR"))
            row, skip = hl.retry_check(s, r.id)
            self.assertTrue(skip)
            # สแกนใหม่แล้วผ่าน -> แถวเก่าส่งซ้ำไม่ได้แล้ว
            r2 = hl.verify(s, "CB26110001", "E", "A", "WO1", part_no="PN1", now=self.day1)
            self.assertTrue(r2.ok)
            with self.assertRaises(ValueError):
                hl.retry_check(s, r.id)
            with self.assertRaises(ValueError):
                hl.retry_check(s, r2.id)        # ไม่ได้ FAIL เพราะ FITS

    def test_test_mode_rules(self):
        with hl.open_store(self.app) as s:
            hl.generate(self.app, "ceramic_box", 1, "WO1", part_no="PN1", now=self.day1, store=s)
            r = hl.verify(s, "cb26110001", "E", "A", "WO1", part_no="PN1", now=self.day1, test=True)
            self.assertEqual((r.ok, r.serial, r.test), (True, "CB26110001_test", True))
            r = hl.verify(s, "CB26110001_TEST", "E", "A", "WO1", part_no="PN1", now=self.day1, test=True)
            self.assertEqual(r.serial, "CB26110001_test")      # ไม่เติมซ้ำ
            self.assertTrue(hl.verify(s, "CB26110001", "E", "A", "WO1", part_no="PN1", now=self.day1).ok)  # test ไม่นับ
            r = hl.verify(s, "CB26110001_test", "E", "A", "WO1", part_no="PN1", now=self.day1)
            self.assertEqual(r.reason, "TEST_SERIAL")
            self.assertEqual(hl.verify(s, "CB26119999", "E", "A", "WO1", part_no="PN1", test=True).reason, "NOT_FOUND")


class EnvFileTest(Base):
    def test_load(self):
        f = self.dir / ".env"
        f.write_text("# comment\n\nFITS_URL=https://x/svc\nexport FITS_USER = 'u 1'\n"
                     'FITS_PASSWORD="p#1"\nFITS_REVISION=2 # tail comment\nFITS_PROJECT_ID=<project id>\n',
                     encoding="utf-8")
        env = {"FITS_URL": "old", "OTHER": "keep"}
        keys = hl.load_env_file(f, environ=env)
        self.assertEqual(keys, ["FITS_URL", "FITS_USER", "FITS_PASSWORD", "FITS_REVISION"])
        self.assertEqual(env, {"FITS_URL": "https://x/svc", "OTHER": "keep", "FITS_USER": "u 1",
                               "FITS_PASSWORD": "p#1", "FITS_REVISION": "2"})
        self.assertNotIn("FITS_PROJECT_ID", env)          # <...> = ยังไม่ได้ตั้ง

    def test_no_override_and_missing_file(self):
        f = self.dir / ".env"
        f.write_text("A=1\n", encoding="utf-8")
        env = {"A": "0"}
        hl.load_env_file(f, environ=env, override=False)
        self.assertEqual(env["A"], "0")
        self.assertEqual(hl.load_env_file(self.dir / "nope.env", environ=env), [])

    def test_bad_line(self):
        f = self.dir / ".env"
        f.write_text("not a pair\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            hl.load_env_file(f, environ={})

    def test_example_file_sets_nothing(self):
        env = {}
        self.assertEqual(hl.load_env_file(ROOT / ".env.example", environ=env), [])
        self.assertEqual(env, {})


class StoreTest(unittest.TestCase):
    def test_migrates_old_verifications_table(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "old.db"
            c = sqlite3.connect(db)
            c.execute("CREATE TABLE batches (id INTEGER PRIMARY KEY, lot TEXT, created_at TEXT)")
            c.execute("INSERT INTO batches VALUES (1, 'W', 't')")
            c.execute("CREATE TABLE verifications (id INTEGER PRIMARY KEY AUTOINCREMENT, scanned_at TEXT NOT NULL,"
                      " raw_code TEXT NOT NULL, serial TEXT NOT NULL, product TEXT NOT NULL DEFAULT '',"
                      " en TEXT NOT NULL, shift TEXT NOT NULL, workorder TEXT NOT NULL, result TEXT NOT NULL,"
                      " reason TEXT NOT NULL DEFAULT '')")
            c.execute("INSERT INTO verifications (scanned_at, raw_code, serial, en, shift, workorder, result)"
                      " VALUES ('t', 'A', 'A', 'e', 's', 'w', 'PASS')")
            c.commit()
            c.close()
            with Store(db) as s:
                rows = s.list_verifications()
                self.assertEqual(s.list_batches()[0]["part_no"], "")
                self.assertEqual(rows[0]["part_no"], "")
                self.assertEqual((len(rows), rows[0]["iqr"]), (1, ""))
                with s.transaction():
                    s.add_verification("t", "B", "B", "", "e", "s", "w", "PASS", "", iqr="Q1")
                self.assertEqual(s.list_verifications()[0]["iqr"], "Q1")

    def test_primary_key_blocks_duplicates(self):
        with tempfile.TemporaryDirectory() as d, Store(Path(d) / "x.db") as s:
            with s.transaction():
                s.add_batch("p", "", ["A1"], [1], "all", "t", "now")
            with self.assertRaises(Exception):
                with s.transaction():
                    s.add_batch("p", "", ["A2", "A1"], [2, 1], "all", "t", "now")
            self.assertEqual(len(s.list_batches()), 1)
            self.assertEqual(s.existing(["A1", "A2"]), ["A1"])


if __name__ == "__main__":
    unittest.main()
