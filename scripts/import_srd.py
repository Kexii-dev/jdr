"""Convertit le pack OCF « 5e SRD 5.2 » au format de données du projet.

Source : le paquet npm `@opencharacter/5e-srd-5.2` (CC-BY-4.0), qui structure
le SRD 5.2.1 de Wizards of the Coast. On n'en garde que ce dont le moteur a
besoin, dans des fichiers JSON simples, versionnés dans le dépôt.

    npm pack @opencharacter/5e-srd-5.2 && tar xzf opencharacter-5e-srd-5.2-*.tgz
    uv run python scripts/import_srd.py package src/jdr/rules/dnd5e/data/srd52
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ABILITIES = ["str", "dex", "con", "int", "wis", "cha"]


def load_dir(pack: Path, kind: str) -> list[dict[str, Any]]:
    folder = pack / "content" / kind
    return [yaml.safe_load(p.read_text()) for p in sorted(folder.glob("*.yaml"))]


def short(item_id: str) -> str:
    """`weapons.longsword` -> `longsword`."""
    return item_id.split(".", 1)[1]


def tag_values(
    effects: list[dict[str, Any]], target: str, prefix: str, starting: bool
) -> list[str]:
    out = []
    for e in effects or []:
        if e.get("target") != target or e.get("op") != "grant":
            continue
        if not starting and "startingClass" in str(e.get("when", "")):
            continue
        tag = (e.get("value") or {}).get("tag")
        if isinstance(tag, str) and tag.startswith(prefix):
            out.append(tag.removeprefix(prefix))
    return out


def weapon_categories(effects: list[dict[str, Any]]) -> list[str]:
    out = []
    for e in effects or []:
        if e.get("target") == "proficiencies.weapons":
            where = str(((e.get("value") or {}).get("query") or {}).get("where", ""))
            m = re.search(r"category == '(\w+)'", where)
            if m:
                out.append(m.group(1))
    return out


def find_choice(doc: dict[str, Any], choice_id: str) -> dict[str, Any] | None:
    for c in doc.get("choices") or []:
        if c.get("id") == choice_id:
            return c
    return None


def spellcasting_ability(pack: Path, cls: str) -> str | None:
    path = pack / "content" / "features" / cls / "spellcasting.yaml"
    if not path.exists():
        path = pack / "content" / "features" / cls / "pact-magic.yaml"
    if not path.exists():
        return None
    m = re.search(r"abilities\.(\w+)\.mod", path.read_text())
    return m.group(1) if m else None


def classes(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for doc in load_dir(pack, "classes"):
        cid = short(doc["id"])
        effects = doc.get("effects") or []
        skills = find_choice(doc, "skills") or {}
        values = (skills.get("from") or {}).get("values") or []
        out.append(
            {
                "id": cid,
                "name": names[doc["id"] + ".name"],
                "hit_die": int(doc["fields"]["hitDie"].removeprefix("1d")),
                "saving_throws": tag_values(effects, "proficiencies.saves", "save.", True),
                "armor": tag_values(effects, "proficiencies.armor", "", True),
                "weapons": weapon_categories(effects),
                "skill_choices": [v.removeprefix("skill.") for v in values],
                "skill_count": int(skills.get("pick", 0)),
                "spellcasting_ability": spellcasting_ability(pack, cid),
            }
        )
    return out


def species(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for doc in load_dir(pack, "species"):
        f = doc.get("fields") or {}
        traits = [short(g["item"]) for g in doc.get("grants") or [] if "item" in g]
        out.append(
            {
                "id": short(doc["id"]),
                "name": names[doc["id"] + ".name"],
                "size": f.get("size", "medium"),
                "speed": f.get("speed", 30),
                "traits": traits,
            }
        )
    return out


def backgrounds(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for doc in load_dir(pack, "backgrounds"):
        effects = doc.get("effects") or []
        abilities: list[str] = []
        text = yaml.safe_dump(find_choice(doc, "ability-increase") or {})
        m = re.search(r"values:\s*\n?\s*-?\s*\[?([a-z, \n-]+)\]?", text)
        if m:
            abilities = [a for a in re.findall(r"[a-z]{3}", m.group(1)) if a in ABILITIES][:3]
        feat = next(
            (short(g["item"]) for g in doc.get("grants") or [] if g["item"].startswith("feats.")),
            None,
        )
        out.append(
            {
                "id": short(doc["id"]),
                "name": names[doc["id"] + ".name"],
                "ability_options": abilities,
                "skills": tag_values(effects, "proficiencies.skills", "skill.", True),
                "feat": feat,
            }
        )
    return out


def weapons(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for doc in load_dir(pack, "weapons"):
        f = doc["fields"]
        props = [t.removeprefix("property.") for t in doc.get("tags") or []]
        props = [p for p in props if p not in {"simple", "martial", "melee", "ranged"}]
        props = [p for p in props if not p.startswith("mastery.")]
        out.append(
            {
                "id": short(doc["id"]),
                "name": names[doc["id"] + ".name"],
                "category": f["category"],
                "kind": f["range"],
                "damage": None if f.get("damage") is None else str(f["damage"]),
                "damage_type": f.get("damageType"),
                "versatile_damage": f.get("versatileDamage"),
                "normal_range": f.get("normalRange"),
                "long_range": f.get("longRange"),
                "properties": props,
                "mastery": f.get("mastery"),
                "weight": f.get("weight", 0),
                "cost_gp": f.get("cost", 0),
            }
        )
    return out


def armor(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for doc in load_dir(pack, "armor"):
        f = doc["fields"]
        out.append(
            {
                "id": short(doc["id"]),
                "name": names[doc["id"] + ".name"],
                "category": f["category"],
                "base_ac": f["baseAc"],
                "add_dex": bool(f.get("addDex", False)),
                "max_dex": f.get("maxDex"),
                "strength": f.get("strength"),
                "stealth_disadvantage": bool(f.get("stealthDisadvantage", False)),
                "weight": f.get("weight", 0),
                "cost_gp": f.get("cost", 0),
            }
        )
    return out


def gear(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    return [
        {
            "id": short(doc["id"]),
            "name": names[doc["id"] + ".name"],
            "category": (doc.get("fields") or {}).get("category", "adventuring-gear"),
            "weight": (doc.get("fields") or {}).get("weight", 0),
            "cost_gp": (doc.get("fields") or {}).get("cost", 0),
        }
        for doc in load_dir(pack, "gear")
    ]


def spells(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for doc in load_dir(pack, "spells"):
        f = doc["fields"]
        out.append(
            {
                "id": short(doc["id"]),
                "name": names[doc["id"] + ".name"],
                "level": f["level"],
                "school": f.get("school"),
                "classes": [short(c) for c in f.get("classes") or []],
                "casting_time": f.get("castingTime"),
                "range_kind": f.get("rangeKind"),
                "range": f.get("range"),
                "components": [
                    c for c, k in (("V", "verbal"), ("S", "somatic"), ("M", "material")) if f.get(k)
                ],
                "concentration": bool(f.get("concentration", False)),
                "ritual": bool(f.get("ritual", False)),
                "duration": f.get("durationUnit"),
                "description": names.get(doc["id"] + ".description", ""),
            }
        )
    return out


def monsters(pack: Path, names: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    root = pack / "content" / "monsters"
    for doc in load_dir(pack, "monsters"):
        f = doc["fields"]
        mid = short(doc["id"])
        actions = []
        for entry in f.get("entries") or []:
            path = root / mid / f"{entry.rsplit('.', 1)[1]}.yaml"
            a = yaml.safe_load(path.read_text()) if path.exists() else {"fields": {}}
            af = a.get("fields") or {}
            actions.append(
                {
                    "id": entry.rsplit(".", 1)[1],
                    "name": names.get(entry + ".name", entry),
                    "kind": af.get("kind", "trait"),
                    "attack": af.get("attack"),
                    "to_hit": af.get("toHit"),
                    "reach": af.get("reach"),
                    "normal_range": af.get("normalRange"),
                    "long_range": af.get("longRange"),
                    "damage": None if af.get("damage") is None else str(af["damage"]),
                    "damage_type": af.get("damageType"),
                    "description": names.get(entry + ".description", ""),
                }
            )
        out.append(
            {
                "id": mid,
                "name": names[doc["id"] + ".name"],
                "size": f.get("size"),
                "creature_type": f.get("creatureType"),
                "ac": f.get("ac"),
                "hp": f.get("hp"),
                "hit_dice": f.get("hitDice"),
                "speed": f.get("speed", 30),
                "abilities": {a: f.get(a, 10) for a in ABILITIES},
                "initiative": f.get("initiative"),
                "cr": f.get("cr"),
                "xp": f.get("xp"),
                "actions": actions,
            }
        )
    return out


def main(pack: Path, out_dir: Path) -> None:
    names: dict[str, str] = json.loads((pack / "dist" / "i18n" / "en.json").read_text())
    version = json.loads((pack / "package.json").read_text())["version"]
    out_dir.mkdir(parents=True, exist_ok=True)
    tables = {
        "classes": classes(pack, names),
        "species": species(pack, names),
        "backgrounds": backgrounds(pack, names),
        "weapons": weapons(pack, names),
        "armor": armor(pack, names),
        "gear": gear(pack, names),
        "spells": spells(pack, names),
        "monsters": monsters(pack, names),
    }
    for name, rows in tables.items():
        rows.sort(key=lambda r: r["id"])
        (out_dir / f"{name}.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        print(f"{name:12} {len(rows)}")
    (out_dir / "SOURCE.md").write_text(
        f"Généré par `scripts/import_srd.py` depuis `@opencharacter/5e-srd-5.2` {version}.\n\n"
        'This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1")\n'
        "by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1\n"
        "is licensed under the Creative Commons Attribution 4.0 International License,\n"
        "available at https://creativecommons.org/licenses/by/4.0/legalcode.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
