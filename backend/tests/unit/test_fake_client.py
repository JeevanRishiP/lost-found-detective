"""Unit tests for FakeAIClient deterministic NLP, embedding, question, and grading logic."""

from app.agents.fake_client import FakeAIClient
from app.schemas.common import ItemCategory, ItemType
from app.schemas.item import PrivateVaultTrait
from app.schemas.verification import VerificationQuestion, VerifyAnswerItem


async def test_fake_client_analyze_embed_questions_and_grading() -> None:
    client = FakeAIClient()

    # Unknown category with no matching keywords stays OTHER; summary > 350 chars truncates
    long_desc = "Unusual decorative wooden sculpture " + ("detail " * 60)
    analyzed = await client.analyze_item(
        item_type=ItemType.LOST,
        title="Carved Figurine",
        description=long_desc,
        user_category=ItemCategory.OTHER,
        image_bytes=None,
        image_mime_type=None,
    )
    assert analyzed.category == ItemCategory.OTHER
    assert analyzed.public_summary.endswith("...")
    assert len(analyzed.public_summary) <= 350

    # Stop-word-only text embeds deterministically without zero division
    stop_vec = await client.embed("the and for my lost item")
    assert stop_vec[0] == 1.0
    assert len(stop_vec) == 128

    # Generate questions handles duplicate kinds, >3 traits, and 0 traits
    many_traits = [
        PrivateVaultTrait(trait_id="1", kind="STICKER", description="Silver star sticker"),
        PrivateVaultTrait(trait_id="2", kind="STICKER", description="Another sticker"),
        PrivateVaultTrait(trait_id="3", kind="SCRATCH", description="Scuff on corner"),
        PrivateVaultTrait(trait_id="4", kind="CONTENTS", description="Metro card inside"),
        PrivateVaultTrait(trait_id="5", kind="INSCRIPTION", description="Initials J.R."),
    ]
    q_many = await client.generate_questions(item_summary="Wallet", traits=many_traits)
    assert len(q_many) == 3

    q_empty = await client.generate_questions(item_summary="Wallet", traits=[])
    assert len(q_empty) == 3

    # Grading: stop-word-only answers -> 0; partial FINDER_NOTE falls through; trait match passes
    qs = [
        VerificationQuestion(question_id="q1", prompt="Q1?"),
        VerificationQuestion(question_id="q2", prompt="Q2?"),
        VerificationQuestion(question_id="q3", prompt="Q3?"),
    ]
    stop_grade = await client.grade_answers(
        item_summary="Brown leather wallet",
        traits=many_traits[:1],
        questions=qs,
        answers=[
            VerifyAnswerItem(question_id="q1", answer="the item"),
            VerifyAnswerItem(question_id="q2", answer="for my"),
            VerifyAnswerItem(question_id="q3", answer="lost near"),
        ],
    )
    assert stop_grade.score == 0

    note_traits = [
        PrivateVaultTrait(trait_id="n1", kind="FINDER_NOTE", description="Yellow smiley sticker"),
    ]
    weak_note = await client.grade_answers(
        item_summary="Black Sony headphones",
        traits=note_traits,
        questions=qs,
        answers=[
            VerifyAnswerItem(question_id="q1", answer="blue leather case"),
            VerifyAnswerItem(question_id="q2", answer="plain fabric"),
            VerifyAnswerItem(question_id="q3", answer="nothing special"),
        ],
    )
    assert weak_note.score < 75

    strong_trait = await client.grade_answers(
        item_summary="Brown leather wallet",
        traits=[PrivateVaultTrait(trait_id="t1", kind="STICKER", description="Silver star decal")],
        questions=qs,
        answers=[
            VerifyAnswerItem(question_id="q1", answer="Silver star decal on the corner"),
            VerifyAnswerItem(question_id="q2", answer="Silver star decal"),
            VerifyAnswerItem(question_id="q3", answer="Brown wallet"),
        ],
    )
    assert strong_trait.score >= 75
