import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import catalog
import main
import phone
import samsung


class FakePhone:
    def __init__(self):
        self.settings = {key: "1" for key in phone.TEMP}
        self.settings["global zen_mode"] = "0"
        self.clear_count = 0

    def setting(self, name):
        return self.settings[name]

    def shell(self, cmd):
        if cmd.startswith("settings put "):
            key, value = cmd.removeprefix("settings put ").rsplit(" ", 1)
            self.settings[key] = value
        elif cmd.startswith("cmd notification set_dnd "):
            self.settings["global zen_mode"] = "0" if cmd.endswith("off") else "1"
        else:
            raise AssertionError(cmd)

    def clear_notifications(self):
        self.clear_count += 1
        return True


class WorkflowTests(unittest.TestCase):
    def test_multiple_phones_need_a_pinned_target(self):
        devices = "a device model:other transport_id:4\nb device model:SM_S9060 transport_id:3"
        self.assertRaises(phone.Stop, phone.select, devices)
        self.assertEqual(phone.select(devices, 3)[0], "3")
        self.assertRaises(phone.Stop, phone.select, devices, 2)
        self.assertRaises(phone.Stop, phone.select, "abc unauthorized transport_id:3", 3)

    @patch("phone.time.sleep")
    def test_exception_restores_every_setting(self, _):
        p, state = FakePhone(), {"pending":{}}
        before = p.settings.copy()
        with self.assertRaises(KeyboardInterrupt):
            with phone.environment(p, state, lambda: None):
                self.assertEqual(p.clear_count, 1)
                self.assertEqual(p.settings, phone.TEMP)
                raise KeyboardInterrupt()
        self.assertEqual(p.settings, before)
        self.assertFalse(state["pending"])

    @patch("phone.time.sleep")
    def test_recover_only_our_writes(self, _):
        p, state = FakePhone(), {"pending":{}}
        p.settings["global zen_mode"] = "2"
        with self.assertRaises(phone.Stop):
            with phone.environment(p, state, lambda: None):
                self.assertEqual(p.setting("global zen_mode"), "2")
                p.settings["system simple_status_bar"] = "0"
        self.assertEqual(p.setting("system simple_status_bar"), "0")
        self.assertEqual(state["pending"], {"system simple_status_bar":"1"})
        self.assertEqual(p.setting("secure notification_badging"), "1")

    def test_app_identity_and_confirmation_owner(self):
        focus = "topResumedActivity=ActivityRecord{1 u0 com.android.settings/.applications.InstalledAppDetails t1}"
        detail = "Intent { act=android.settings.APPLICATION_DETAILS_SETTINGS dat=package:"+catalog.PACKAGE+" }"
        samsung.require_target(focus+"\n"+detail)
        for bad in [focus.replace("u0", "u10")+"\n"+detail, focus+"\n"+detail.replace(".pro", ".pro.fake")]:
            self.assertRaises(phone.Stop, samsung.require_target, bad)
        ui = ET.Element("root")
        for rid, label in (("message", "要允许应用程序在后台无限制地运行吗？这可能会导致耗电量增加。"),
                           ("button2", "取消"), ("button1", "允许")):
            ET.SubElement(ui, "node", {"resource-id":"android:id/"+rid, "package":samsung.POWER,
                                      "text":label,"enabled":"true","bounds":"[0,0][10,10]"})
        self.assertEqual(samsung.confirmation(ui), (5,5))
        ui[-1].set("package","other")
        self.assertRaises(phone.Mismatch, samsung.confirmation, ui)
        ui[-1].set("package",samsung.POWER)
        ui[0].set("text","不是"+ui[0].get("text"))
        self.assertRaises(phone.Mismatch, samsung.confirmation, ui)

    def test_external_battery_change_is_preserved(self):
        device = Mock(w=1080,h=2340)
        for value in ["深度休眠","受限制"]:
            state = {"original":"优化", "undo_target":True,"expected":"不受限制"}
            with patch("samsung.choice",return_value=(value,{})):
                self.assertRaises(phone.Stop,samsung.Samsung(device,state,lambda:None).restore,"start")
            device.tap.assert_not_called()
            self.assertTrue(state["undo_target"])

    def test_interrupted_remote_cleanup_resumes(self):
        p = phone.Phone.__new__(phone.Phone)
        p.shell = Mock(side_effect=phone.Stop("offline"))
        state = {}
        p.track(state,lambda:None)
        path = p.allocate(".xml")
        self.assertRaises(phone.Stop,p.release,path)
        self.assertTrue(main.needs_recovery(state))
        p.shell = Mock(return_value="")
        self.assertRaises(phone.Stop,p.release,"/data/local/tmp/guide_../../unowned.xml")
        p.shell.assert_not_called()
        p.release(path)
        self.assertFalse(main.needs_recovery(state))

    @patch("phone.time.sleep")
    def test_missing_setting_is_not_a_clean_device(self, _):
        p = FakePhone()
        before = p.settings.copy()
        p.settings["global zen_mode"] = "null"
        with self.assertRaises(phone.Stop):
            with phone.environment(p, {"pending":{}},lambda:None):
                self.fail("Entered recording with unknown DND state")
        self.assertEqual(p.settings["secure edge_enable"], before["secure edge_enable"])

    @patch("main.Phone")
    @patch("main.time.sleep")
    def test_bounded_retries(self, _, factory):
        with TemporaryDirectory() as temp:
            args = SimpleNamespace(root=Path(temp),transport=3,authorized=True,mode="record",
                                   feature="start",retries=2)
            factory.return_value.key = "guide-test"
            factory.return_value.info = {}
            phone.save(args.root/"guide-test.json", {})
            with patch("main.attempt",side_effect=phone.Mismatch("changed")) as task:
                self.assertRaises(phone.Stop,main.device_work,args)
                self.assertEqual(task.call_count,3)
            with patch("main.attempt",side_effect=[phone.Mismatch("late banner"),None]) as task:
                main.device_work(args)
                self.assertEqual(task.call_count,2)
            with patch("main.attempt",side_effect=phone.Stop("owner changed")) as task:
                self.assertRaises(phone.Stop,main.device_work,args)
                self.assertEqual(task.call_count,1)

    def test_only_pending_after_own_action_is_planned(self):
        device = Mock(w=1080,h=2340)
        state = {}
        ui = samsung.Samsung(device,state,lambda:None)
        ui.remember("优化")
        self.assertFalse(main.needs_recovery(state))
        ui.battery_page = Mock(return_value=("深度休眠",{}))
        self.assertRaises(phone.Stop,ui.rehearse,"start")
        ui.restore("start")
        device.tap.assert_not_called()
        self.assertFalse(main.needs_recovery(state))
        ui.writing("不受限制")
        self.assertTrue(main.needs_recovery(state))

    @patch("phone.time.sleep")
    def test_notifications_are_read_back(self, _):
        p = phone.Phone.__new__(phone.Phone)
        p.shell = Mock()
        p.tap = Mock()
        p.notification_button = Mock(side_effect=[(540,1500),None])
        self.assertTrue(p.clear_notifications())
        self.assertEqual(p.notification_button.call_count,2)
        p.notification_button = Mock(return_value=(540,1500))
        self.assertRaises(phone.Mismatch,p.clear_notifications)
        self.assertEqual(p.notification_button.call_count,3)
        self.assertEqual(phone.TEMP["system simple_status_bar"], "2")

    def test_no_capture_without_rehearsal(self):
        p = FakePhone()
        p.w, p.h = 1080, 2340
        ui = samsung.Samsung(p, {}, lambda: None)
        self.assertRaises(phone.Stop, ui.record, "lock", None)
        first = bytes(180*390)
        changed = bytearray(first)
        for y in range(88, 113):
            changed[y*180+78:y*180+103] = bytes([255]*25)
        self.assertRaises(phone.Mismatch, ui.match, changed, (540,600), first, "tap")

    @patch("main.media.inspect", return_value={"errors":[]})
    def test_export_is_gated_and_never_replaces(self, _):
        with TemporaryDirectory() as temp:
            folder = Path(temp)/"runs"/"demo"
            folder.mkdir(parents=True)
            name = catalog.filename("galaxy10","lock")
            source = folder/name
            source.write_bytes(b"candidate")
            state = dict(feature="lock", confirmed=True, rehearsal=["recents","task_icon","lock"],
                         pending={}, undo_target=False, device={"package":catalog.PACKAGE},
                         original=False, restored_target=False, reference=catalog.reference("galaxy10","lock"),
                         video={"errors":[]}, sha256=main.digest(source))
            phone.save(folder/"report.json",state)
            self.assertRaises(phone.Stop, main.export, Path(temp), folder, "legacy candidate")
            state["render_profile"] = main.PROFILE
            phone.save(folder/"report.json", state)
            self.assertRaises(phone.Stop, main.export, Path(temp), folder, "")
            source.write_bytes(b"changed")
            self.assertRaises(phone.Stop, main.export, Path(temp), folder, "review")
            source.write_bytes(b"candidate")
            with patch.object(Path, "cwd", return_value=Path(temp)), patch.object(sys, "argv", [
                    "main.py", "export", "--root", temp, "--run", str(folder), "--review", "review"]):
                main.main()
            self.assertRaises(FileExistsError, main.export, Path(temp), folder, "review")
            self.assertEqual((Path(temp)/"docs"/"android-background-guide-recorder"/name).read_bytes(), b"candidate")

    @patch("main.device_work")
    def test_record_and_recovery_require_explicit_batch(self, device_work):
        for mode in ("record", "rehearse", "recover"):
            with self.subTest(mode=mode), patch.object(sys, "argv", ["main.py", mode, "--authorized"]), \
                    patch("sys.stderr"):
                with self.assertRaises(SystemExit) as error:
                    main.main()
                self.assertEqual(error.exception.code, 2)
        device_work.assert_not_called()

    @patch("main.process")
    def test_reprocess_keeps_original_and_requires_new_review(self, process):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root/"runs"/"previous"
            source.mkdir(parents=True)
            raw = source/"raw.mp4"
            raw.write_bytes(b"original")
            state = dict(feature="start", confirmed=True, rehearsal=["battery"], original="A",
                         restored_target="A", device={"package":catalog.PACKAGE}, reviewed=True,
                         reference=catalog.reference("galaxy10","start"), video={}, review="old",
                         sha256="old", output="old.mp4")
            phone.save(source/"report.json", state)
            result = main.reprocess(root, source)
            process.assert_called_once_with(result)
            self.assertNotEqual(result, source)
            self.assertEqual((result/"raw.mp4").read_bytes(), b"original")
            updated = json.loads((result/"report.json").read_text(encoding="utf-8"))
            self.assertFalse({"reviewed","review","video","sha256","output"} & updated.keys())
            self.assertEqual(json.loads((source/"report.json").read_text(encoding="utf-8")), state)
            state["raw_sha256"] = main.digest(raw)
            phone.save(source/"report.json", state)
            raw.write_bytes(b"tampered")
            self.assertRaises(phone.Stop, main.reprocess, root, source)
            process.assert_called_once()


if __name__ == "__main__":
    unittest.main()
