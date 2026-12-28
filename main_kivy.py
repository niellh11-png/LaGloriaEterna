from __future__ import annotations

import csv
import gzip
import json
import random
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image as KivyImage
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.utils import platform

APP_TITLE = "La Gloria Eterna"
BASE_DIR = Path(__file__).resolve().parent
CORE_DIR = BASE_DIR / "core"

for _p in (CORE_DIR, BASE_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

try:
    from season_engine import simulate_full_season
except ImportError:

    @dataclass
    class _SimSummary:
        season: int
        lines: list[str]
        awards: dict[str, Any]

    def simulate_full_season(dataset: dict[str, Any], season: int, rng: random.Random) -> _SimSummary:
        comps = dataset.get("competitions", {})
        clubs = list(dataset.get("clubs", {}).keys()) or ["CLB_JUV", "CLB_INT"]
        lines = [f"Temporada {season} (demo):"]
        for cid, meta in comps.items():
            champ = rng.choice(clubs)
            runner = rng.choice([c for c in clubs if c != champ] or clubs)
            dataset.setdefault("trophy_history", {}).setdefault(cid, []).append(
                {
                    "season": season,
                    "champion_id": champ,
                    "runner_up_id": runner,
                    "decided_by": "points",
                    "note": "sim demo",
                }
            )
            lines.append(f"  {meta.get('name', cid)} -> {champ}")
        awards = {
            "ballon_dor": {"name": "Dušan Vlahović", "club_name": "Juventus FC", "score": 41.2},
            "best_goalkeeper": {"name": "Guardameta Demo", "club_name": "Inter Milan", "score": 9.3},
            "golden_boot": {"name": "Dušan Vlahović", "club_name": "Juventus FC", "goals": 27, "assists": 8},
        }
        dataset.setdefault("awards_history", {})[str(season)] = awards
        return _SimSummary(season=season, lines=lines, awards=awards)


try:
    from squad_lifecycle import run_squad_lifecycle
except ImportError:

    @dataclass
    class _LifecycleReport:
        season: int
        lines: list[str]

    def run_squad_lifecycle(dataset: dict[str, Any], season: int, rng: random.Random) -> _LifecycleReport:
        clubs = list(dataset.get("clubs", {}).keys()) or ["CLB_JUV", "CLB_SC"]
        entry = {
            "season": season,
            "type": "transfer",
            "player_name": f"Talento #{rng.randint(10, 99)}",
            "from_club_name": clubs[0],
            "to_club_name": clubs[-1],
            "fee_m": 15.0,
        }
        dataset.setdefault("transfer_history", []).append(entry)
        return _LifecycleReport(season=season, lines=[f"Mercado {season}: 1 movimiento demo."])


try:
    from save_diagnostics import export_summary_csv, export_summary_json, verify_save_integrity
except ImportError:

    @dataclass
    class _DiagReport:
        ok: bool
        file_exists: bool
        file_size_bytes: int
        counts: dict[str, int]
        errors: list[str]
        warnings: list[str]

        def format_text(self) -> str:
            return (
                f"Estado: {'OK' if self.ok else 'ERRORES'}\n"
                f"Archivo existe: {self.file_exists} ({self.file_size_bytes} bytes)\n"
                f"Conteos: {self.counts}\n"
                f"Errores: {self.errors or ['Ninguno']}\n"
                f"Avisos: {self.warnings or ['Ninguno']}"
            )

    def verify_save_integrity(save_path: Path, dataset: dict[str, Any]) -> _DiagReport:
        exists = save_path.is_file()
        errors: list[str] = []
        warnings: list[str] = [] if exists else ["Aún no se ha generado el archivo .json.gz."]

        for key in ("competitions", "clubs", "players"):
            if not isinstance(dataset.get(key), dict):
                errors.append(f"Falta o es inválido el bloque '{key}'.")

        if exists:
            try:
                with gzip.open(save_path, "rt", encoding="utf-8") as fh:
                    json.load(fh)
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"Archivo de guardado corrupto: {exc}")

        return _DiagReport(
            ok=not errors,
            file_exists=exists,
            file_size_bytes=save_path.stat().st_size if exists else 0,
            counts={
                "competitions": len(dataset.get("competitions", {})),
                "clubs": len(dataset.get("clubs", {})),
                "players": len(dataset.get("players", {})),
                "transfers": len(dataset.get("transfer_history", [])),
                "retirements": len(dataset.get("retirement_history", [])),
            },
            errors=errors,
            warnings=warnings,
        )

    def export_summary_json(output_path: Path, dataset: dict[str, Any], **_: Any) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")
        return output_path

    def export_summary_csv(output_path: Path, dataset: dict[str, Any]) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["competition_id", "season", "champion_id", "runner_up_id", "note"])
            for cid, entries in dataset.get("trophy_history", {}).items():
                for e in entries:
                    writer.writerow(
                        [
                            cid,
                            e.get("season", ""),
                            e.get("champion_id", ""),
                            e.get("runner_up_id", ""),
                            e.get("note", ""),
                        ]
                    )
        return output_path


def _norm(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def _resolve_crest_path(crest_path: str | None) -> Path | None:
    if not crest_path:
        return None
    for candidate in (BASE_DIR / crest_path, BASE_DIR / "assets" / crest_path):
        if candidate.is_file():
            return candidate
    return None


def build_sample_dataset() -> dict[str, Any]:
    """Dataset de demostración para La Gloria Eterna."""
    return {
        "current_season": 1,
        "competitions": {
            "ITA_1D": {"id": "ITA_1D", "name": "Serie A", "type": "league", "tier": 1},
            "ITA_CUP": {"id": "ITA_CUP", "name": "Coppa Italia", "type": "cup", "tier": 1},
            "PER_1D": {"id": "PER_1D", "name": "Liga 1", "type": "league", "tier": 1},
            "UCL": {"id": "UCL", "name": "UEFA Champions League", "type": "continental", "tier": 1},
            "LIB": {"id": "LIB", "name": "Copa Libertadores", "type": "continental", "tier": 1},
            "UEFA_SUPERCUP": {"id": "UEFA_SUPERCUP", "name": "Supercopa UEFA", "type": "supercup"},
        },
        "clubs": {
            "CLB_JUV": {
                "id": "CLB_JUV",
                "name": "Juventus FC",
                "division_id": "ITA_1D",
                "reputation": 90,
                "crest_path": "crests/CLB_JUV.png",
            },
            "CLB_INT": {
                "id": "CLB_INT",
                "name": "Inter Milan",
                "division_id": "ITA_1D",
                "reputation": 91,
                "crest_path": "crests/CLB_INT.png",
            },
            "CLB_MIL": {
                "id": "CLB_MIL",
                "name": "AC Milan",
                "division_id": "ITA_1D",
                "reputation": 88,
                "crest_path": "crests/CLB_MIL.png",
            },
            "CLB_NAP": {
                "id": "CLB_NAP",
                "name": "SSC Napoli",
                "division_id": "ITA_1D",
                "reputation": 87,
                "crest_path": "crests/CLB_NAP.png",
            },
            "CLB_SC": {
                "id": "CLB_SC",
                "name": "Sporting Cristal",
                "division_id": "PER_1D",
                "reputation": 78,
                "crest_path": "crests/CLB_SC.png",
            },
            "CLB_UNI": {
                "id": "CLB_UNI",
                "name": "Universitario",
                "division_id": "PER_1D",
                "reputation": 77,
                "crest_path": "crests/CLB_UNI.png",
            },
            "CLB_RMA": {
                "id": "CLB_RMA",
                "name": "Real Madrid",
                "division_id": "UCL",
                "reputation": 95,
                "crest_path": "crests/CLB_RMA.png",
            },
            "CLB_FLA": {
                "id": "CLB_FLA",
                "name": "Flamengo",
                "division_id": "LIB",
                "reputation": 84,
                "crest_path": "crests/CLB_FLA.png",
            },
        },
        "players": {
            "PLY_VLAH": {"id": "PLY_VLAH", "name": "Dušan Vlahović", "club_id": "CLB_JUV", "position": "FWD", "age": 26},
            "PLY_LAUT": {"id": "PLY_LAUT", "name": "Lautaro Martínez", "club_id": "CLB_INT", "position": "FWD", "age": 28},
            "PLY_LEAO": {"id": "PLY_LEAO", "name": "Rafael Leão", "club_id": "CLB_MIL", "position": "FWD", "age": 26},
            "PLY_BELL": {"id": "PLY_BELL", "name": "Jude Bellingham", "club_id": "CLB_RMA", "position": "MID", "age": 23},
        },
        "trophy_history": {},
        "awards_history": {},
        "transfer_history": [],
        "retirement_history": [],
    }


def _make_nav_bar(app: "LaGloriaEternaApp") -> BoxLayout:
    nav = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
    for screen_name, label in (
        ("home", "Inicio"),
        ("clubs", "Clubes"),
        ("sim", "Temporada"),
        ("save", "Guardado"),
    ):
        btn = Button(text=label)
        btn.bind(on_release=lambda _b, target=screen_name: app.switch_to(target))
        nav.add_widget(btn)
    return nav


class HomeScreen(Screen):
    def __init__(self, app: "LaGloriaEternaApp", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.app = app
        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        root.add_widget(Label(text=APP_TITLE, font_size="22sp", bold=True, size_hint_y=None, height=dp(44)))

        self.summary_label = Label(text="", halign="left", valign="top")
        self.summary_label.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        root.add_widget(self.summary_label)

        sim_btn = Button(text="Simular siguiente temporada", size_hint_y=None, height=dp(48))
        sim_btn.bind(on_release=lambda _b: self.app.run_next_season())
        root.add_widget(sim_btn)
        root.add_widget(_make_nav_bar(app))
        self.add_widget(root)

    def on_pre_enter(self, *_: Any) -> None:
        self.refresh()

    def refresh(self) -> None:
        ds = self.app.dataset
        season = ds.get("current_season", 1)
        self.summary_label.text = (
            f"Temporada actual: {season}\n"
            f"Competiciones: {len(ds.get('competitions', {}))}\n"
            f"Clubes: {len(ds.get('clubs', {}))}\n"
            f"Jugadores: {len(ds.get('players', {}))}\n"
            f"Fichajes registrados: {len(ds.get('transfer_history', []))}"
        )


class ClubsScreen(Screen):
    def __init__(self, app: "LaGloriaEternaApp", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.app = app
        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))

        filter_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self.search_input = TextInput(hint_text="Buscar club o jugador...", multiline=False)
        self.search_input.bind(text=lambda *_: self.refresh())
        self.comp_spinner = Spinner(text="Todas", values=["Todas"], size_hint_x=0.45)
        self.comp_spinner.bind(text=lambda *_: self.refresh())
        filter_row.add_widget(self.search_input)
        filter_row.add_widget(self.comp_spinner)
        root.add_widget(filter_row)

        self.list_grid = GridLayout(cols=1, spacing=dp(6), size_hint_y=None)
        self.list_grid.bind(minimum_height=self.list_grid.setter("height"))
        scroll = ScrollView()
        scroll.add_widget(self.list_grid)
        root.add_widget(scroll)

        root.add_widget(_make_nav_bar(app))
        self.add_widget(root)

    def on_pre_enter(self, *_: Any) -> None:
        comps = ["Todas"] + sorted(self.app.dataset.get("competitions", {}).keys())
        self.comp_spinner.values = comps
        self.refresh()

    def refresh(self) -> None:
        self.list_grid.clear_widgets()
        query = _norm(self.search_input.text)
        comp_filter = self.comp_spinner.text
        clubs = self.app.dataset.get("clubs", {})
        players = self.app.dataset.get("players", {})

        for club_id, club in sorted(clubs.items(), key=lambda kv: -kv[1].get("reputation", 0)):
            if comp_filter != "Todas" and club.get("division_id") != comp_filter:
                continue

            club_players = [p for p in players.values() if p.get("club_id") == club_id]
            haystack = " ".join([club.get("name", ""), *(p.get("name", "") for p in club_players)])
            if query and query not in _norm(haystack):
                continue

            row = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(8))
            crest_file = _resolve_crest_path(club.get("crest_path"))
            if crest_file is not None:
                row.add_widget(KivyImage(source=str(crest_file), size_hint_x=None, width=dp(44)))

            info = (
                f"{club.get('name', club_id)} ({club.get('division_id', '-')}) "
                f"- Rep {club.get('reputation', 0)} | Jugadores: {len(club_players)}"
            )
            btn = Button(text=info, halign="left")
            btn.bind(on_release=lambda _b, cid=club_id: self._show_club_popup(cid))
            row.add_widget(btn)
            self.list_grid.add_widget(row)

    def _show_club_popup(self, club_id: str) -> None:
        club = self.app.dataset.get("clubs", {}).get(club_id, {})
        roster = [
            f"- {p.get('name')} ({p.get('position', '?')}, {p.get('age', '?')} años)"
            for p in self.app.dataset.get("players", {}).values()
            if p.get("club_id") == club_id
        ]
        body = Label(text="\n".join(roster) or "Sin jugadores registrados.")
        Popup(title=club.get("name", club_id), content=body, size_hint=(0.85, 0.6)).open()


class SimulationScreen(Screen):
    def __init__(self, app: "LaGloriaEternaApp", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.app = app
        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))

        btn = Button(text="Simular temporada completa", size_hint_y=None, height=dp(48))
        btn.bind(on_release=lambda _b: self.app.run_next_season())
        root.add_widget(btn)

        self.log_label = Label(text="Pulsa el botón para simular una temporada.", halign="left", valign="top", size_hint_y=None)
        self.log_label.bind(
            width=lambda w, width: setattr(w, "text_size", (width, None)),
            texture_size=lambda w, tex: setattr(w, "height", max(tex[1], dp(100))),
        )
        scroll = ScrollView()
        scroll.add_widget(self.log_label)
        root.add_widget(scroll)

        root.add_widget(_make_nav_bar(app))
        self.add_widget(root)

    def set_log(self, text: str) -> None:
        self.log_label.text = text


class SaveScreen(Screen):
    def __init__(self, app: "LaGloriaEternaApp", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.app = app
        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))

        actions = GridLayout(cols=2, size_hint_y=None, height=dp(100), spacing=dp(6))
        for label, handler in (
            ("Guardar (.json.gz)", lambda _b: self.app.save_game()),
            ("Verificar integridad", lambda _b: self.refresh()),
            ("Exportar JSON", lambda _b: self.app.export_json()),
            ("Exportar CSV", lambda _b: self.app.export_csv()),
        ):
            b = Button(text=label)
            b.bind(on_release=handler)
            actions.add_widget(b)
        root.add_widget(actions)

        self.status_label = Label(text="", halign="left", valign="top")
        self.status_label.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        root.add_widget(self.status_label)

        root.add_widget(_make_nav_bar(app))
        self.add_widget(root)

    def on_pre_enter(self, *_: Any) -> None:
        self.refresh()

    def refresh(self, extra: str = "") -> None:
        report = verify_save_integrity(self.app.save_path, self.app.dataset)
        text = report.format_text()
        if extra:
            text = f"{extra}\n\n{text}"
        self.status_label.text = text


class LaGloriaEternaApp(App):
    def build(self) -> ScreenManager:
        self.title = APP_TITLE
        if platform not in ("android", "ios"):
            Window.size = (420, 760)

        save_dir = Path(self.user_data_dir) if platform in ("android", "ios") else BASE_DIR / "saves"
        save_dir.mkdir(parents=True, exist_ok=True)
        self.save_path = save_dir / "savegame.json.gz"
        self.export_dir = save_dir / "exports"
        self.rng = random.Random()
        self.dataset = self._load_or_init_dataset()

        self.sm = ScreenManager(transition=SlideTransition(duration=0.2))
        self.home_screen = HomeScreen(self, name="home")
        self.clubs_screen = ClubsScreen(self, name="clubs")
        self.sim_screen = SimulationScreen(self, name="sim")
        self.save_screen = SaveScreen(self, name="save")

        for screen in (self.home_screen, self.clubs_screen, self.sim_screen, self.save_screen):
            self.sm.add_widget(screen)

        Clock.schedule_once(lambda _dt: self.home_screen.refresh(), 0)
        return self.sm

    def _load_or_init_dataset(self) -> dict[str, Any]:
        if self.save_path.is_file():
            try:
                with gzip.open(self.save_path, "rt", encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict) and "clubs" in loaded:
                    return loaded
            except (OSError, json.JSONDecodeError):
                pass
        return build_sample_dataset()

    def switch_to(self, name: str) -> None:
        self.sm.current = name

    def run_next_season(self) -> None:
        season = int(self.dataset.get("current_season", 1))
        sim_summary = simulate_full_season(self.dataset, season, self.rng)
        lifecycle = run_squad_lifecycle(self.dataset, season, self.rng)
        self.dataset["current_season"] = season + 1
        self.save_game()

        lines = [*sim_summary.lines, "", *lifecycle.lines]
        self.sim_screen.set_log("\n".join(lines))
        self.home_screen.refresh()
        self.switch_to("sim")

    def save_game(self) -> None:
        self.save_path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(self.save_path, "wt", encoding="utf-8") as fh:
            json.dump(self.dataset, fh, ensure_ascii=False)
        if self.sm.current == "save":
            self.save_screen.refresh(f"Guardado en: {self.save_path}")

    def export_json(self) -> None:
        out = export_summary_json(self.export_dir / "summary.json", self.dataset)
        self.save_screen.refresh(f"JSON exportado en: {out}")

    def export_csv(self) -> None:
        out = export_summary_csv(self.export_dir / "trophies.csv", self.dataset)
        self.save_screen.refresh(f"CSV exportado en: {out}")


if __name__ == "__main__":
    LaGloriaEternaApp().run()
