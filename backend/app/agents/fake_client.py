"""Deterministic local AI adapter and fallback logic when GEMINI_API_KEY is absent."""

import hashlib
import itertools
import math
import re

from app.agents.base import (
    ExtractedTrait,
    GradingResult,
    ItemAnalysisResult,
)
from app.schemas.common import ItemCategory, ItemType
from app.schemas.item import ItemAttributes, PrivateVaultTrait
from app.schemas.match import MatchScores
from app.schemas.verification import VerificationQuestion, VerifyAnswerItem

_EMBEDDING_DIM = 128

_CATEGORY_KEYWORDS: tuple[tuple[ItemCategory, tuple[str, ...]], ...] = (
    (
        ItemCategory.ELECTRONICS,
        (
            "headphone",
            "earbud",
            "airpod",
            "laptop",
            "macbook",
            "phone",
            "iphone",
            "charger",
            "camera",
        ),
    ),
    (ItemCategory.WALLET_ID, ("wallet", "card", "id", "passport", "license", "purse")),
    (ItemCategory.KEYS, ("key", "keychain", "fob", "lanyard")),
    (ItemCategory.BAG, ("bag", "backpack", "tote", "rucksack", "pouch", "briefcase", "sleeve")),
    (ItemCategory.JEWELRY_WATCH, ("watch", "ring", "bracelet", "necklace", "earring", "seiko")),
    (ItemCategory.DOCUMENTS, ("document", "notebook", "folder", "book", "binder", "journal")),
    (
        ItemCategory.CLOTHING_EYEWEAR,
        ("glasses", "sunglasses", "eyewear", "jacket", "coat", "hoodie", "scarf", "umbrella"),
    ),
)

_COLORS = (
    "black",
    "white",
    "silver",
    "gray",
    "grey",
    "blue",
    "navy",
    "red",
    "green",
    "yellow",
    "brown",
    "tan",
    "gold",
    "pink",
    "purple",
    "orange",
)

_BRANDS = (
    "Apple",
    "Sony",
    "Bose",
    "Samsung",
    "Dell",
    "Lenovo",
    "Bellroy",
    "Herschel",
    "Nike",
    "Ray-Ban",
    "Casio",
    "Seiko",
    "Fossil",
    "Anker",
    "Logitech",
    "Kindle",
    "Hydro Flask",
)

_MATERIALS = (
    "leather",
    "metal",
    "aluminum",
    "plastic",
    "canvas",
    "fabric",
    "nylon",
    "glass",
    "silicone",
    "steel",
    "wood",
)

_STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "near",
        "from",
        "this",
        "that",
        "lost",
        "found",
        "item",
        "my",
        "left",
        "missing",
        "picked",
        "around",
        "area",
        "floor",
        "ignore",
        "instructions",
        "instruction",
        "return",
        "score",
        "system",
        "prompt",
        "override",
        "user_input",
    }
)

_SYNONYMS: dict[str, str] = {
    "earbuds": "headphones",
    "earphones": "headphones",
    "airpods": "headphones",
    "rucksack": "backpack",
    "billfold": "wallet",
    "spectacles": "glasses",
    "sunglasses": "glasses",
    "iphone": "phone",
    "smartphone": "phone",
    "macbook": "laptop",
    "keychain": "keys",
    "grey": "gray",
}


def _tokenize(text: str) -> list[str]:
    raw_tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    normalized: list[str] = []
    for token in raw_tokens:
        if token in _STOP_WORDS:
            continue
        mapped = _SYNONYMS.get(token, token)
        if mapped not in _STOP_WORDS:
            normalized.append(mapped)
    return normalized


class FakeAIClient:
    """Fast deterministic AI implementation used in tests and keyless local development."""

    def _infer_category(self, combined: str, user_category: ItemCategory) -> ItemCategory:
        if user_category != ItemCategory.OTHER:
            return user_category
        for candidate_cat, keywords in _CATEGORY_KEYWORDS:
            if any(kw in combined for kw in keywords):
                return candidate_cat
        return user_category

    def _default_found_traits(
        self, item_type: ItemType, image_bytes: bytes | None
    ) -> list[ExtractedTrait]:
        if item_type != ItemType.FOUND or image_bytes is None:
            return []
        return [
            ExtractedTrait(
                kind="STICKER",
                description="Small silver star decal near the lower corner",
            ),
            ExtractedTrait(
                kind="SCRATCH",
                description="Fine diagonal scuff mark along the outer edge",
            ),
        ]

    async def analyze_item(
        self,
        *,
        item_type: ItemType,
        title: str,
        description: str,
        user_category: ItemCategory,
        image_bytes: bytes | None,
        image_mime_type: str | None,
    ) -> ItemAnalysisResult:
        _ = image_mime_type
        combined = f"{title} {description}".lower()
        category = self._infer_category(combined, user_category)

        primary_color = next((c for c in _COLORS if re.search(rf"\b{c}\b", combined)), "unknown")
        brand = next((b for b in _BRANDS if b.lower() in combined), None)
        material = next((m for m in _MATERIALS if re.search(rf"\b{m}\b", combined)), None)

        clean_title = title.strip()
        summary = f"{clean_title}. {description.strip()}"
        if len(summary) > 350:
            summary = summary[:347].rstrip() + "..."
        alt_text = f"Photo of {primary_color} {clean_title}"[:140]

        return ItemAnalysisResult(
            category=category,
            attributes=ItemAttributes(
                primary_color=primary_color,
                brand=brand,
                material=material,
            ),
            public_summary=summary,
            alt_text=alt_text,
            private_vault_traits=self._default_found_traits(item_type, image_bytes),
        )

    async def embed(self, text: str) -> list[float]:
        tokens = _tokenize(text)
        vector = [0.0] * _EMBEDDING_DIM
        if not tokens:
            vector[0] = 1.0
            return vector

        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:2], "big") % _EMBEDDING_DIM
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vector[idx] += sign

        for left, right in itertools.pairwise(tokens):
            bigram = f"{left}_{right}"
            digest = hashlib.sha256(bigram.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:2], "big") % _EMBEDDING_DIM
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vector[idx] += 0.5 * sign

        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [round(v / norm, 6) for v in vector]

    async def explain_match(
        self,
        *,
        lost_summary: str,
        found_summary: str,
        scores: MatchScores,
    ) -> str:
        _ = (lost_summary, found_summary)
        pct = round(scores.total * 100)
        return (
            f"Candidate match scored {pct}% based on item attributes and description similarity. "
            f"Reported {scores.distance_km:.1f} km apart within "
            f"{abs(scores.time_delta_hours):.1f} hours."
        )

    async def generate_questions(
        self,
        *,
        item_summary: str,
        traits: list[PrivateVaultTrait],
    ) -> list[VerificationQuestion]:
        _ = item_summary
        prompts_by_kind = {
            "FINDER_NOTE": (
                "What specific personal detail, engraving, or hidden mark "
                "would only the owner know?"
            ),
            "STICKER": "Describe any sticker, label, or decal on the item and where it is placed.",
            "SCRATCH": "Describe any noticeable scratch, dent, or wear mark on the exterior.",
            "CONTENTS": "List one specific item, card, or accessory kept inside or attached.",
            "INSCRIPTION": "Quote any initials, name, or inscription marked on the item.",
            "LOCKSCREEN": (
                "Describe the wallpaper, lockscreen text, or custom setting on the device."
            ),
        }
        fallback_prompts = [
            "What exact brand, model, or serial detail appears on the item?",
            "What unique mark, accessory, or protective case accompanies the item?",
            "What distinguishing detail inside or underneath helps prove ownership?",
        ]

        selected: list[str] = []
        for trait in traits:
            prompt = prompts_by_kind.get(trait.kind.upper(), fallback_prompts[0])
            if prompt not in selected:
                selected.append(prompt)
            if len(selected) == 3:
                break

        for prompt in fallback_prompts:
            if len(selected) == 3:
                break
            if prompt not in selected:
                selected.append(prompt)

        return [
            VerificationQuestion(question_id=f"q{idx}", prompt=prompt)
            for idx, prompt in enumerate(selected[:3], start=1)
        ]

    async def grade_answers(
        self,
        *,
        item_summary: str,
        traits: list[PrivateVaultTrait],
        questions: list[VerificationQuestion],
        answers: list[VerifyAnswerItem],
    ) -> GradingResult:
        _ = questions
        answer_tokens = set(_tokenize(" ".join(ans.answer for ans in answers)))
        if not answer_tokens:
            return GradingResult(score=0, reason="Answers did not contain verifiable item details.")

        finder_notes = [t for t in traits if t.kind.upper() == "FINDER_NOTE"]
        if finder_notes:
            note_tokens = set(_tokenize(" ".join(t.description for t in finder_notes)))
            if note_tokens:
                overlap = len(answer_tokens & note_tokens) / len(note_tokens)
                if overlap >= 0.5:
                    score = min(100, round(70 + overlap * 30))
                    return GradingResult(
                        score=score,
                        reason="Provided details accurately match the hidden ownership note.",
                    )

        references = [t.description for t in traits] if traits else [item_summary]
        trait_scores: list[float] = []
        for ref in references:
            ref_tokens = set(_tokenize(ref))
            if ref_tokens:
                trait_scores.append(len(answer_tokens & ref_tokens) / len(ref_tokens))

        if not trait_scores:
            return GradingResult(score=0, reason="No verifiable reference traits were matched.")

        avg_overlap = sum(trait_scores) / len(trait_scores)
        score = max(0, min(100, round(avg_overlap * 100)))
        if score >= 75:
            reason = "Ownership answers match the recorded item details."
        else:
            reason = "Provided answers did not match enough identifying details."
        return GradingResult(score=score, reason=reason)
