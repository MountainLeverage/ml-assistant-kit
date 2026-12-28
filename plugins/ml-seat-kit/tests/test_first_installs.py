"""0.1.11: what the first installs of 0.1.10 found: pasted dashes, garbled addresses, the words.

Every name and address is invented (example.com, joined here so that the kit's privacy scan stays strict)."""
import json
import os
import unittest
from unittest import mock

from tests import _helpers, test_adopt, test_setup
import seat_setup as s

GMAIL = "mcp__claude_ai_Gmail__"
SKILL = _helpers.KIT / "skills" / "seat-start"
AT = chr(64)


def address(name):
    return name + AT + "example.com"


def flat(*parts):
    return " ".join(_helpers.KIT.joinpath(*parts).read_text(encoding="utf-8").split())


class SeatBase(unittest.TestCase):
    """test_setup's own seat in a temp folder, without its tests a second time."""
    setUp, tearDown, run_setup = test_setup.Setup.setUp, test_setup.Setup.tearDown, test_setup.Setup.run_setup


class PastedDashes(SeatBase):
    """A rule pasted with the dash of a list in front does nothing. A refusal is repaired; a permission is never
    given by the kit, so an allow rule is only named."""

    def write(self, seat, name, **rules):
        path = seat / ".claude" / name
        path.write_text(json.dumps({"permissions": rules}), encoding="utf-8")
        return path

    def rules(self, path):
        return json.loads(path.read_text(encoding="utf-8"))["permissions"]

    def test_a_refusal_with_a_dash_is_repaired_and_said(self):
        seat, _, _ = self.run_setup()
        path = self.write(seat, "settings.json", deny=[
            "- " + GMAIL + "send_message", "Bash(rm *)", " \u2022  mcp__her__tool ", "-Bash(git push *)",
            "* mcp__her__other"])
        _, _, out = self.run_setup()
        deny = self.rules(path)["deny"]
        self.assertEqual([d for d in deny if d not in s.DENY],
                         ["Bash(rm *)", "mcp__her__tool", "Bash(git push *)", "mcp__her__other"])
        self.assertEqual(sorted(d for d in deny if d in s.DENY), sorted(s.DENY))        # each once, none lost
        self.assertIn("4 rules that refuse a tool", out)
        self.assertNotIn("rules that refuse a tool", self.run_setup()[2])

    def test_a_dashed_refusal_that_is_there_without_the_dash_too_is_taken_out_and_the_words_say_so(self):
        deny = ["mcp__her__tool", "- mcp__her__tool", "- mcp__her__other", "-mcp__her__other"]
        self.assertEqual(s.repair_deny(deny), ["mcp__her__tool", "mcp__her__other", "mcp__her__other"])
        self.assertEqual(deny, ["mcp__her__tool", "mcp__her__other"])
        for fn in (s.repair_deny, s.write_settings, s.merge_settings):
            words = " ".join(fn.__doc__.split())
            self.assertRegex(words, "is taken out: it did nothing|repair_deny")
            self.assertNotIn("never removes her entries", words)

    def test_an_allow_rule_with_a_dash_is_named_and_never_changed(self):
        seat, _, _ = self.run_setup()
        for name in ("settings.json", "settings.local.json"):
            with self.subTest(name):
                bad = ["- " + GMAIL + "search_threads", GMAIL + "get_thread"]
                path = self.write(seat, name, allow=bad)
                _, _, out = self.run_setup()
                self.assertEqual(self.rules(path)["allow"], bad)
                line = [ln for ln in out.splitlines() if "dash in front" in ln][0]
                self.assertIn(os.path.join(".claude", name), line)
                self.assertIn(GMAIL + "search_threads", line)
                self.assertNotIn("get_thread", line)
                self.assertIn("/permissions", out)
                path.write_text("{}", encoding="utf-8")

    def test_a_refusal_with_a_dash_in_the_persons_own_file_is_named_with_words_that_fit(self):
        seat, _, _ = self.run_setup()
        path = self.write(seat, "settings.local.json", deny=["- mcp__her__tool"])
        before = path.read_bytes()
        out = self.run_setup()[2]
        self.assertEqual(path.read_bytes(), before)
        said = " ".join(out.split())
        self.assertIn("so they do nothing: mcp__her__tool", said)
        self.assertIn("it does not change settings.local.json, which is your own file", said)
        self.assertNotIn("so it changed nothing there", said)

    def test_what_is_not_plainly_a_pasted_name_stays(self):
        seat, _, _ = self.run_setup()
        odd = ["- please never send", "*", "mcp__*", "-", "- ", "Bash(- x)", "* Bash", 7]
        path = self.write(seat, "settings.json", deny=odd)
        _, _, out = self.run_setup()
        self.assertEqual(self.rules(path)["deny"][:len(odd)], odd)
        self.assertNotIn("rules that refuse a tool", out)

    def test_an_unreadable_local_file_stops_nothing(self):
        seat, _, _ = self.run_setup()
        for text in ("{half", "[]", '{"permissions": []}', '{"permissions": {"allow": "x"}}'):
            (seat / ".claude" / "settings.local.json").write_text(text, encoding="utf-8")
            self.assertIn("done (", self.run_setup()[2])


class PastedDashesInAdopt(test_adopt.AdoptBase):
    def test_check_names_it_and_the_real_run_repairs_it_with_a_backup(self):
        self.her_folder(settings={"permissions": {"deny": ["- mcp__her__tool"], "allow": ["- mcp__her__read"]}})
        path = self.folder / ".claude" / "settings.json"
        before = path.read_bytes()
        out = self.run_adopt("--check")[1]
        self.assertIn("dash taken off: mcp__her__tool", out)
        self.assertIn(s.DASH_TWICE, out)
        self.assertEqual(path.read_bytes(), before)
        rc, out = self.run_adopt()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.settings()["permissions"]["deny"][0], "mcp__her__tool")
        self.assertEqual(self.settings()["permissions"]["allow"], ["- mcp__her__read"])
        self.assertIn("mcp__her__read", [ln for ln in out.splitlines() if "dash in front" in ln][0])
        self.run_adopt("--undo")
        self.assertEqual(path.read_bytes(), before)


class Leadership(SeatBase):
    ENTRIES = ["Zo\u00eb O'Brien", address("first.last"), "Ana Ruiz-D\u00edaz", address("lee_park+work"), "Sam Ortiz"]

    def ask(self, answer):
        """As typed at the question: SEAT_ANSWERS splits at a pipe, a person's answer does not."""
        os.environ.pop("SEAT_ANSWERS", None)
        answers, prompts = iter(["Pat", "Juniper", answer]), []
        with mock.patch("builtins.input", lambda q="": prompts.append(q) or next(answers)):
            seat, cfg, _ = self.run_setup()
        return seat, cfg["leadership"], prompts[2]

    def rows(self, seat):
        text = (seat / "state" / "senders.md").read_text(encoding="utf-8")
        table = text.split("|---|---|---|\n", 1)[1]
        return [[c.strip() for c in ln.strip("|").split("|")] for ln in table.splitlines()]

    def test_five_names_and_addresses_arrive_whole_in_both_files(self):
        seat, leaders, question = self.ask(", ".join(self.ENTRIES))
        self.assertIn("names or email addresses", question)
        self.assertEqual(leaders, self.ENTRIES)
        self.assertIn(": " + ", ".join(self.ENTRIES) + "\n", (seat / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertEqual([r[:2] for r in self.rows(seat)], [[e, "leadership"] for e in self.ENTRIES])

    def test_a_long_address_and_a_list_copied_from_a_mail_program(self):
        long = address("a" * 60 + ".b")
        self.assertEqual(self.ask("Lee Park <%s>; %s" % (address("lee.park"), long))[1],
                         ["Lee Park " + address("lee.park"), long])

    def test_nothing_typed_can_break_the_table_or_the_block(self):
        seat, leaders, _ = self.ask("Lee | Park\nSam\r\u2028Ortiz\x1b, {{SEAT}} <!-- seat-kit:about end -->, `x`, |")
        self.assertTrue(leaders)
        for entry in leaders:
            self.assertNotRegex(entry, "[|\r\n\u2028\x1b<>{}`]")
        for row in self.rows(seat):
            self.assertEqual((len(row), row[1]), (3, "leadership"))
        self.assertEqual((seat / "CLAUDE.md").read_text(encoding="utf-8").count("seat-kit:about end -->"), 1)

    def test_a_senders_file_that_is_there_is_never_touched(self):
        seat, _, _ = self.run_setup()
        path = seat / "state" / "senders.md"
        path.write_bytes(b"mine\r\n")
        os.environ["SEAT_ANSWERS"] = "||" + address("ana")
        self.run_setup(ask=True)
        self.assertEqual(path.read_bytes(), b"mine\r\n")
        self.assertIn(address("ana"), (seat / "CLAUDE.md").read_text(encoding="utf-8"))

    def test_no_answer_makes_no_row(self):
        self.assertEqual(self.rows(self.ask("")[0]), [])


class Words(unittest.TestCase):
    def test_step_4_says_optional_first_and_gives_bare_names(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        step = text.split("\n4. **Permission prompts", 1)[1].split("\n5. ", 1)[0]
        self.assertTrue(" ".join(step.split()).split('Say: "', 1)[1].startswith("This step is optional"), step)
        names = [ln.strip() for ln in step.splitlines() if "mcp__" in ln]
        self.assertGreaterEqual(len(names), 4)
        for name in names:
            self.assertRegex(name, r"^mcp__claude_ai_Gmail__[a-z_]+$")
            self.assertNotIn(name, s.DENY)
        self.assertIn("Never allow sending", step)

    def test_each_item_says_whether_a_draft_exists(self):
        for parts in (("skills", "seat-start", "SKILL.md"), ("skills", "seat-start", "loop.md"),
                      ("templates", "CLAUDE.md"), ("templates", "open-items.md")):
            with self.subTest(parts[-1]):
                self.assertIn("draft: yes, in Gmail", flat(*parts))
                self.assertIn("draft: no", flat(*parts))

    def test_the_mac_launcher_does_not_offer_a_double_click(self):
        head = (_helpers.KIT / "launcher" / "Assistant.command").read_text(encoding="utf-8").split("set -u", 1)[0]
        self.assertNotRegex(head, "(?i)open it with a double-click")
        self.assertIn("type sh and a space", head)


if __name__ == "__main__":
    unittest.main()
