"""Synthetic archives only. Never load a library or execute a binary."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
import bian_assets as stock
import bian_kit

ELF = b"\x7fELF\x02\x01" + bytes(12) + b"\x3e\x00fixture"


class Assets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.assets = self.base / "assets"
        self.assets.mkdir()
        self.dest = self.base / "out"
        (self.assets / "opus").write_bytes(ELF)
        for name, prefix in (("asr", "vosk/"), ("voice", stock.CN), ("tts", ("bin/", "share/"))):
            with zipfile.ZipFile(self.assets / name, "w") as archive:
                for path in stock.REQUIRED:
                    if path.startswith(prefix):
                        archive.writestr(path, ELF)
        for var, name in (("WHEEL","asr"), ("MODEL","voice")):
            p = patch.object(stock, var, stock.sha(self.assets / name))
            p.start()
            self.addCleanup(p.stop)

    def test_preflight_rechecks_tree_and_recovery(self):
        config = dict(role="gateway", voice_stock=str(self.dest),
                      voice_digest=stock.stage(self.assets, self.dest))
        active = dict(config)
        stock.configure(active)
        self.assertTrue(active["require_voice"])
        self.assertEqual(active["tts"]["engine"], "espeak-ng")
        path = self.dest / stock.DATA / "cmn_dict"
        path.unlink()
        with self.assertRaises(ValueError):
            stock.configure(dict(config))
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            stock.configure(dict(config))
        path.write_bytes(ELF)
        stock.configure(dict(config))
        with self.assertRaises(ValueError):
            stock.configure(dict(config, asr={"engine": "other"}))

    def test_supervised_stock_requires_the_same_digest_and_explicit_switch(self):
        cfg = dict(role="gateway",voice_stock=str(self.dest),voice_digest=stock.stage(self.assets,self.dest))
        active = dict(cfg,stock_process_isolation=True)
        stock.configure(active)
        self.assertIs(active["asr"]["process_isolation"],True)
        stock.configure(cfg)
        self.assertNotIn("process_isolation",cfg["asr"])
        for bad in (dict(stock_process_isolation=True),dict(stock_process_isolation="false"),
                    dict(voice_stock=str(self.dest),role="gateway",stock_process_isolation=True,voice_digest="0"*64)):
            with self.assertRaises(ValueError):
                stock.configure(bad)

    def test_wrong_arch_missing_model_no_partial_install(self):
        (self.assets / "opus").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            stock.stage(self.assets, self.dest)
        self.assertFalse(self.dest.exists())
        (self.assets / "opus").write_bytes(ELF)
        with self.assertRaises(FileNotFoundError):
            stock.stage(self.assets, self.dest, True)
        (self.assets / "voice").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            stock.stage(self.assets, self.dest)
        self.assertFalse(self.dest.exists())

    def test_cn_empty_config_is_required_and_tts_matches_role(self):
        from bian_runtime import check

        stock.stage(self.assets, self.dest)
        cfg = self.dest / stock.CN / "ivector/online_cmvn.conf"
        cfg.write_bytes(b"")
        digest = stock.tree(self.dest)
        cfg.unlink()
        with self.assertRaisesRegex(ValueError, "online_cmvn"):
            stock.tree(self.dest)
        cfg.write_bytes(b"")
        self.assertEqual(stock.tree(self.dest), digest)
        tts = dict(engine="espeak-ng", binary=str(self.dest / "bin/espeak-ng"),
                   data=str(self.dest / "share"))
        with self.assertRaisesRegex(ValueError, "gateway"):
            check(dict(role="hub", tts=tts))
        (self.dest / stock.DATA / "cmn_dict").unlink()
        with self.assertRaisesRegex(ValueError, "cmn_dict"):
            check(dict(role="gateway", tts=tts))
        with self.assertRaisesRegex(ValueError, "local eSpeak"):
            check(dict(role="gateway", tts=dict(tts, url="http://127.0.0.1")))

    def test_standard_tts_zip_parents_and_exact_binary_name(self):
        with zipfile.ZipFile(self.assets / "tts", "a") as archive:
            archive.mkdir("bin/")
            archive.mkdir("share/")
        self.assertTrue(stock.stage(self.assets, self.dest))
        with zipfile.ZipFile(self.assets / "tts", "a") as archive:
            archive.writestr("bin/espeak-ng.extra", ELF)
        with self.assertRaisesRegex(ValueError, "unsafe"):
            stock.stage(self.assets, self.base / "extra")

    def test_reject_zip_traversal_and_inventory_escape(self):
        with zipfile.ZipFile(self.assets / "tts", "a") as archive:
            archive.writestr(stock.DATA + "/../../../bad", b"x")
        with self.assertRaises(ValueError):
            stock.stage(self.assets, self.dest)
        spec = self.assets / "inventory"
        (self.base / "outside").write_bytes(ELF)
        spec.write_text(json.dumps([dict(name="other", file="../outside", version="1",
            source="https://example.invalid/pkg", license="test", approved=True,
            sha256=stock.sha(self.base / "outside"))]))
        with self.assertRaises(ValueError):
            bian_kit.copy_approved(spec, self.dest)
        self.assertFalse(self.dest.exists())

    def test_import_inference_independent_of_voice_and_reject_wrong_target(self):
        (self.assets / "llm").write_bytes(b"synthetic")
        binary = self.assets / "inference"
        executable = (b"MZ" + bytes(58) + (64).to_bytes(4, "little")
                      + b"PE\0\0\x64\x86" + bytes(16) + b"\x02\0\x0b\x02")
        with patch.object(stock, "GGUF", stock.sha(self.assets / "llm")):
            for target, payload, other in [("windows", executable, "linux"), ("linux", ELF, "windows")]:
                dest = self.base / target
                binary.write_bytes(payload)
                inventory = {k: dict(sha256=stock.sha(self.assets / k)) for k in ("llm", "inference")}
                with self.assertRaises(ValueError):
                    stock.stage_inference(self.assets, dest, other, inventory)
                self.assertFalse(dest.exists())
                value = stock.stage_inference(self.assets, dest, target, inventory)
                self.assertEqual(stock.inference_tree(dest, target), value)
                (dest / "model.gguf").write_bytes(b"tampered")
                with self.assertRaises(ValueError):
                    stock.inference_tree(dest, target)
                with self.assertRaises(ValueError):
                    stock.stage_inference(self.assets, dest, target, inventory)
                binary.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "changed during import"):
                    stock.stage_inference(self.assets, self.dest, target, inventory)

    def test_smaller_model_is_explicit_and_credential_stays_out_of_argv(self):
        import local_llm
        model, exe = self.assets/"llm", self.assets/"inference"
        model.write_bytes(b"small")
        exe.write_bytes(ELF)
        inventory = {k: dict(sha256=stock.sha(self.assets/k)) for k in ("llm", "inference")}
        with patch.object(stock, "SMALL_GGUF", stock.sha(model)), \
                patch.object(local_llm, "SMALL_GGUF", stock.sha(model)):
            with self.assertRaises(ValueError):
                stock.stage_inference(self.assets, self.dest, "linux", inventory)
            self.assertFalse(self.dest.exists())
            value = stock.stage_inference(self.assets, self.dest, "linux", inventory, small=True)
            self.assertEqual(stock.inference_tree(self.dest, "linux", small=True), value)
            key = self.base/"key"
            key.write_bytes(b"invalid")
            binary = self.dest/"llama-server"
            with self.assertRaises(ValueError):
                local_llm.command(binary, model, small=True, key_file=key)
            key.write_bytes(b"x"*32+b"\n")
            args = local_llm.command(binary, model, small=True, key_file=key)
            self.assertIn(str(key), args)
            self.assertNotIn("x"*32, str(args))
            self.assertNotIn("--chat-template",args)
            with self.assertRaises(ValueError):
                local_llm.command(binary,model,small=True,companion=True,context=2048)
            pinned=local_llm.command(binary,model,small=True,key_file=key,companion=True,context=2048)
            for name,val in {"--chat-template":"chatml","--parallel":"1","--threads":"2","-c":"2048",
                             "--host":"127.0.0.1","-ngl":"0"}.items():
                self.assertEqual(pinned[pinned.index(name)+1],val)
            with self.assertRaises(ValueError):
                local_llm.command(binary, model)

    def test_companion_capability_probe_rejects_mismatched_servers(self):
        import local_llm
        cfg=dict(total_slots=1,eos_token="<|im_end|>",default_generation_settings=dict(
            n_ctx=2048,params=dict(ignore_eos=False,stop=[],temperature=.8,top_p=.95,top_k=40)))
        msg=dict(role="assistant",content="雨")
        choice=dict(message=msg,finish_reason="stop")
        usage=dict(prompt_tokens=3,completion_tokens=2)
        def request(path,body=None):
            if path=="/props":
                return cfg
            if path=="/apply-template":
                self.assertEqual([m["role"] for m in body["messages"]],["system","user","assistant","user"])
                return dict(prompt=local_llm.template(body["messages"])+extra)
            if path=="/tokenize":
                return dict(tokens=[1,2,3])
            self.assertEqual(path,"/v1/chat/completions")
            return dict(choices=[choice],usage=usage)
        extra=""
        self.assertTrue(local_llm.inspect_companion(request)["exact"])
        for mapping,key,bad in ((cfg,"total_slots",2),(cfg,"eos_token",""),
                                (cfg["default_generation_settings"],"n_ctx",512),
                                (cfg["default_generation_settings"]["params"],"stop",["."]),
                                (choice,"finish_reason","length"),(usage,"prompt_tokens",2),
                                (msg,"role","system"),(msg,"content","<think>"),
                                (msg,"content","</think>"),(msg,"content","<|im_end|>"),
                                (msg,"content",None),(msg,"function_call",{"name":"test"}),
                                (msg,"tool_calls",["action"]),(msg,"reasoning_content","trial")):
            with patch.dict(mapping,{key:bad}),self.assertRaises(ValueError):
                local_llm.inspect_companion(request)
        extra="extra"
        with self.assertRaises(ValueError):
            local_llm.inspect_companion(request)

    def test_non_thinking_pc_bundle_cannot_replace_voice_or_gateway_model(self):
        import local_llm
        model=self.assets/"llm"
        model.write_bytes(b"desktop")
        binary=self.assets/"inference"
        binary.write_bytes(b"MZ"+bytes(58)+(64).to_bytes(4,"little")
                           +b"PE\0\0\x64\x86"+bytes(16)+b"\x02\0\x0b\x02")
        inventory={k: dict(sha256=stock.sha(self.assets/k)) for k in ("llm","inference")}
        key=self.base/"key"
        key.write_bytes(b"a"*32)
        with patch.object(stock,"PC_GGUF",stock.sha(model)),patch.object(local_llm,"PC_GGUF",stock.sha(model)):
            value=stock.stage_inference(self.assets,self.dest,"windows",inventory,pc4=True)
            self.assertEqual(stock.inference_tree(self.dest,"windows",pc4=True),value)
            for target,options in (("windows",{}),("windows",dict(small=True,pc4=True)),("linux",dict(pc4=True))):
                with self.assertRaises(ValueError):
                    stock.inference_tree(self.dest,target,**options)
            exe=self.dest/"llama-server.exe"
            with self.assertRaises(ValueError):
                local_llm.command(exe,model,pc4=True)
            argv=local_llm.command(exe,model,pc4=True,companion=True,key_file=key,context=2048)
            self.assertIn("--jinja",argv)
            self.assertIn(local_llm.PC_TEMPLATE,argv)
            self.assertTrue(local_llm.template([],True).endswith("<think>\n\n</think>\n\n"))
