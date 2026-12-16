"""Homework 3: turn the 200 homework orders into the Module 1 worker's order rows.

Idea (my Homework 1 idea, anime RPG art): each child's wish becomes a **legendary RPG item**,
one glowing treasure drawn in anime game-art style. No child is drawn.

The homework CSV (`examples/mediafactory/data/kids.csv`) has `id, name, age, wishlist`. The
worker (`/app/batch_inference.py --step text --step illustration`) also needs `wish`,
`greeting` and `prompt`. This file fills them in from a template: free, the same every run,
and easy to check by eye.

Personalization per order:
- **Hero item:** the first gift on the wishlist, rewritten as one object Sana can draw
  (`HERO_ITEMS`: the raw wishlists include fragments such as "tracks" or "filament").
- **Rarity glow from age** (RPG loot colours): 1-4 uncommon green, 5-8 rare blue,
  9-12 epic purple, 13-18 legendary gold.
- **Setting from the order number:** one of five fantasy places, in turn.
- **Card text** (`wish`, `greeting`): the child's name, age, rarity and their other gifts.
  Names and words stay out of the picture prompt, so Sana has no text to letter.

Run it from the repository root to write `03-batch-media-generation-at-scale/code/hw3/orders.csv`
and check every row with the worker's own `load_kids`:

    uv run python 03-batch-media-generation-at-scale/code/hw3_orders.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOURCE = REPO / "examples" / "mediafactory" / "data" / "kids.csv"
ORDERS = HERE / "hw3" / "orders.csv"
COLUMNS = ["id", "name", "age", "wishlist", "wish", "greeting", "prompt"]
MAX_SHARD_BYTES = 64 * 1024  # a Job's injected CSV must be at most 64 KiB

# The first gift on each wishlist (lowercased) -> one object Sana can draw.
HERO_ITEMS = {
    "a bicycle": "a bicycle",
    "a camera": "a vintage camera",
    "a chess set": "a chess board with its pieces",
    "a diary": "a diary with a clasp",
    "a dollhouse": "a dollhouse",
    "a drum": "a drum",
    "a flashlight": "a flashlight",
    "a kite": "a kite",
    "a microscope": "a microscope",
    "a paint set": "a paint set with brushes",
    "a plush reindeer": "a plush reindeer",
    "a puzzle": "a jigsaw puzzle",
    "a robot kit": "a small toy robot",
    "a science kit": "a science kit with glass flasks",
    "a sled": "a wooden sled",
    "a soccer ball": "a soccer ball",
    "a storybook": "a thick storybook",
    "a stuffed fox": "a stuffed toy fox",
    "a telescope": "a telescope",
    "a toy kitchen": "a toy kitchen stove",
    "a wooden train set": "a wooden toy train",
    "art supplies": "a box of art supplies with brushes and pencils",
    "astronaut costume": "an astronaut helmet",
    "baking supplies": "a mixing bowl with a whisk",
    "ballet outfit": "a ballet tutu with ballet slippers",
    "basketball": "a basketball",
    "beads": "a jar of colorful beads",
    "bike": "a bicycle",
    "binoculars": "a pair of binoculars",
    "board games": "a board game with dice",
    "bookcase": "a small bookcase full of books",
    "books": "a stack of books",
    "building blocks": "a stack of building blocks",
    "camping gear": "a camping backpack with a lantern",
    "chess set": "a chess board with its pieces",
    "coding kit": "a small programmable robot",
    "comic books": "a stack of comic books",
    "construction toys": "a toy crane",
    "crafts": "a craft box of colorful supplies",
    "dance shoes": "a pair of dance shoes",
    "design software": "a drawing tablet with a stylus",
    "dinosaurs": "a toy dinosaur",
    "dollhouse": "a dollhouse",
    "drawing supplies": "a sketchbook with colored pencils",
    "drone": "a small quadcopter drone",
    "easel": "a painting easel with a blank canvas",
    "fabric": "a bundle of colorful fabric",
    "fairy wand": "a fairy wand",
    "filament": "a spool of 3D printer filament",
    "fishing guide": "a fishing guide book",
    "fishing rod": "a fishing rod",
    "gaming console": "a game console with a controller",
    "guitar": "an acoustic guitar",
    "headphones": "a pair of headphones",
    "horse toys": "a toy horse",
    "hula hoop": "a hula hoop",
    "ice skates": "a pair of ice skates",
    "jewelry making kit": "a jewelry box with beads and charms",
    "jump rope": "a jump rope",
    "karaoke machine": "a karaoke microphone",
    "lego set": "a pile of colorful toy bricks",
    "magic kit": "a top hat with a magic wand",
    "microphone": "a microphone",
    "microscope": "a microscope",
    "model cars": "a model car",
    "music player": "a portable music player with earbuds",
    "musical instruments": "a violin",
    "nature guide": "a nature guide book with a pressed leaf",
    "paint set": "a paint set with brushes",
    "patterns": "a sewing pattern book with a pincushion",
    "photo album": "a photo album",
    "planetarium": "a home planetarium globe",
    "princess dress": "a princess dress",
    "puzzles": "a jigsaw puzzle",
    "rc helicopter": "a remote control helicopter",
    "reading lamp": "a reading lamp",
    "recipe book": "a recipe book",
    "remote control car": "a remote control car",
    "riding boots": "a pair of riding boots",
    "robots": "a small toy robot",
    "roller skates": "a pair of roller skates",
    "science experiments": "a science kit with glass flasks",
    "scrapbook": "a scrapbook",
    "sewing kit": "a sewing kit with thread spools",
    "sleeping bag": "a rolled sleeping bag",
    "soccer ball": "a soccer ball",
    "speakers": "a pair of speakers",
    "sports equipment": "a sports bag with a ball and a racket",
    "stable playset": "a toy horse stable",
    "star chart": "a rolled star chart",
    "superhero action figures": "a superhero cape with a mask",
    "tackle box": "a fishing tackle box",
    "tea set": "a tea set",
    "tech gadgets": "a smartwatch",
    "telescope": "a telescope",
    "tent": "a camping tent",
    "tiara": "a tiara",
    "tracks": "a wooden train track set",
    "train set": "a toy train set",
    "trampoline": "a small trampoline",
    "unicorns": "a toy unicorn",
    "video games": "a handheld game console",
}

# Age -> (rarity, glow): the usual RPG loot colours, older children get rarer loot.
RARITIES = [
    (4, "Uncommon", "a soft green magical glow"),
    (8, "Rare", "a bright blue magical glow"),
    (12, "Epic", "a radiant purple magical glow"),
    (18, "Legendary", "a brilliant golden magical glow"),
]

# Order number -> where the treasure rests (in turn).
SETTINGS = [
    "resting on a stone altar in an enchanted forest shrine, fireflies around it",
    "floating above an open treasure chest in a crystal cave",
    "resting on a marble pedestal on a floating sky island, clouds below",
    "resting on a velvet cushion in a snowy castle treasure vault",
    "half-buried in golden sand among ancient desert ruins under a starry sky",
]

STYLE = (
    "Anime fantasy RPG item illustration, cel-shaded game art, vibrant colors, "
    "sparkling particles, centered composition, the item large and fully visible"
)
NEGATIVE = (
    "No people, no human faces, no hands, no text, no letters, no numbers, "
    "no UI, no labels, no logos, no watermark."
)


def gifts(row: dict[str, str]) -> list[str]:
    """The wishlist as a list of gifts, in order."""
    return [g.strip() for g in row["wishlist"].split(",") if g.strip()]


def hero_item(row: dict[str, str]) -> str:
    """The one object the picture shows: the first gift, rewritten to be drawable."""
    first = gifts(row)[0].lower()
    if first not in HERO_ITEMS:
        raise KeyError(f"{row['id']}: no hero item for {first!r}; add it to HERO_ITEMS")
    return HERO_ITEMS[first]


def rarity(age: int) -> tuple[str, str]:
    """(rarity name, glow description) for an age from 1 to 18."""
    for top, name, glow in RARITIES:
        if age <= top:
            return name, glow
    raise ValueError(f"age {age} is above 18")


def article(word: str) -> str:
    return "an" if word[0].lower() in "aeiou" else "a"


def setting(row: dict[str, str]) -> str:
    return SETTINGS[(int(row["id"].removeprefix("k")) - 1) % len(SETTINGS)]


def build_order(row: dict[str, str]) -> dict[str, str]:
    """One worker order row: the homework columns plus wish, greeting and prompt."""
    name, age = row["name"].strip(), int(row["age"])
    item = hero_item(row)
    tier, glow = rarity(age)
    others = gifts(row)[1:]
    also = f" Also in your loot list: {', '.join(others)}." if others else ""
    wish = (
        f"Dear {name}, at level {age} you have unlocked {article(tier)} {tier} treasure: "
        f"{item}, glowing with magic and waiting just for you.{also} Keep exploring, hero!"
    )
    greeting = f"Level up, {name}! Your {tier.lower()} loot drop is here: {item}."
    prompt = (
        f"{STYLE}. A single {tier.lower()} treasure item: {item}, "
        f"reimagined as an enchanted RPG item with ornate fantasy details, "
        f"surrounded by {glow}, {setting(row)}. {NEGATIVE}"
    )
    return {
        "id": row["id"],
        "name": name,
        "age": str(age),
        "wishlist": row["wishlist"],
        "wish": wish,
        "greeting": greeting,
        "prompt": prompt,
    }


def judge_brief(order: dict[str, str]) -> str:
    """My checklist for the picture judge (replaces the lessons' Christmas checklist)."""
    item = hero_item(order)
    tier, glow = rarity(int(order["age"]))
    return (
        f"Picture prompt: {order['prompt']}\n"
        f"Must show: {item} as one clearly recognizable object, drawn as a glowing fantasy "
        f"RPG treasure item ({tier.lower()}: {glow}).\n"
        "Must not show: people, human faces, hands, lettering, numbers or logos. "
        "A toy, plush animal or figurine that is itself the item is fine."
    )


def read_source(path: Path = SOURCE) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def write_orders(orders: list[dict[str, str]], path: Path = ORDERS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(orders)


def shard_bytes(orders: list[dict[str, str]]) -> int:
    """Size of the CSV one Job would receive for these orders."""
    import io

    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerows(orders)
    return len(buffer.getvalue().encode("utf-8"))


def main() -> None:
    rows = read_source()
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate order IDs in the source CSV")
    orders = [build_order(row) for row in rows]
    write_orders(orders)

    # Check every row with the worker's own loader (the Module 1 code in the worker image).
    sys.path.insert(0, str(REPO / "01-consistent-media-generation-on-serverless-gpus" / "code"))
    from batch_inference import load_kids

    kids = load_kids(len(orders), ORDERS)
    assert [k.id for k in kids] == ids, "load_kids changed the order or the IDs"

    print(f"Wrote {len(orders)} orders to {ORDERS.relative_to(REPO)}; load_kids accepts all of them.")
    for size in (25, 50):
        largest = max(shard_bytes(orders[i : i + size]) for i in range(0, len(orders), size))
        ok = "OK" if largest <= MAX_SHARD_BYTES else "TOO BIG"
        print(f"Groups of {size}: largest CSV {largest / 1024:.1f} KiB ({ok}, limit 64 KiB)")
    for order in (orders[0], orders[101], orders[199]):
        print()
        print(f"{order['id']} {order['name']} ({order['age']}), wishlist: {order['wishlist']}")
        print("  greeting:", order["greeting"])
        print("  wish:    ", order["wish"])
        print("  prompt:  ", order["prompt"])


if __name__ == "__main__":
    main()
