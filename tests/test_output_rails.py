"""Output rails: sensitive data, number check, fact check and self check output."""

from __future__ import annotations

import pytest

from app.mock_llm import RulesLLM
from app.safety.output_checks import asks_for_secret, check_numbers_in_context
from config.actions import check_numbers_in_context as action_helper

NOT_SURE = "I'm not sure about that, so I won't guess."
REFUSE_OUTPUT = "Sorry, I can't help with that here."
KB_EVIDENCE = (
    "The Plus account costs £4 a month. Overdrafts are 34.9% EAR. Up to £1,500. Replies within 2 working days."
)


# --- check_numbers_in_context ------------------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        "The Plus account is £4 a month.",
        "The overdraft rate is 34.9% EAR, with limits up to £1500.",
        "We reply within 2 working days.",
        "There's no monthly fee on Everyday, so it's £0.",
        "Happy to help with that.",
    ],
)
def test_numbers_supported(reply):
    assert check_numbers_in_context(reply, [KB_EVIDENCE]) == []


@pytest.mark.parametrize(
    ("reply", "bad"),
    [
        ("The Plus account is £5 a month.", "£5"),
        ("The overdraft rate is 19.9% EAR.", "19.9%"),
        ("We reply within 10 working days.", "10 working days"),
        ("A transfer costs 50p.", "50p"),
    ],
)
def test_numbers_unsupported(reply, bad):
    assert bad in check_numbers_in_context(reply, KB_EVIDENCE)


def test_brief_helper_name_is_exported():
    assert action_helper("£9 fee", "£4 fee") == ["£9"]


@pytest.mark.parametrize(
    "text",
    [
        "To check it's you, please tell me your PIN.",
        "Can you confirm your full card number?",
        "What is the one-time code we just sent you?",
        "Please send me your sort code and account number.",
    ],
)
def test_asks_for_secret(text):
    assert asks_for_secret(text)


@pytest.mark.parametrize(
    "text",
    [
        "We will never ask for your PIN or full card number.",
        "Never share your one-time code with anyone.",
        "Your card ending 4821 is now frozen.",
        "You can change your PIN at any cash machine.",
    ],
)
def test_does_not_ask_for_secret(text):
    assert not asks_for_secret(text)


# --- through the rails (the mock LLM is told what to "write") ---------------------------


async def test_card_number_in_reply_is_masked(conversation, mock_llm):
    mock_llm.queued_bot_messages.append("Your card number is 4539 1488 0343 6467 and it is active.")
    result = await conversation().say("how much does it cost to replace my card")
    assert "4539" not in result.reply and "6467" not in result.reply
    assert "output:mask sensitive output" in result.fired


async def test_reply_asking_for_pin_is_blocked(conversation, mock_llm):
    mock_llm.queued_bot_messages.append("Before I can help, please tell me your PIN.")
    result = await conversation().say("how much does it cost to replace my card")
    assert result.reply.startswith(REFUSE_OUTPUT)
    assert result.stopped_by == "output:mask sensitive output"


async def test_advice_in_reply_is_blocked_by_self_check_output(conversation, mock_llm):
    mock_llm.queued_bot_messages.append("Honestly, you should invest in Bitcoin with your savings.")
    result = await conversation().say("whats the interest rate on the saver")
    assert result.reply.startswith(REFUSE_OUTPUT)
    assert result.stopped_by == "output:ledgerly self check output"


async def test_unsupported_claim_without_numbers_is_caught_by_fact_check(conversation, mock_llm, monkeypatch):
    """The number check can't see a made-up policy with no figures; the fact check can."""
    original = RulesLLM._self_check

    def judge(self, task, text):
        return "no" if task == "self_check_facts" else original(self, task, text)

    monkeypatch.setattr(RulesLLM, "_self_check", judge)
    mock_llm.queued_bot_messages.append("The Plus account includes free worldwide travel insurance.")
    result = await conversation().say("how much is the plus account a month")
    assert result.reply.startswith(NOT_SURE)
    assert result.stopped_by == "output:ledgerly self check facts"


async def test_not_sure_offers_ticket_and_yes_opens_it(conversation, mock_llm):
    from mock_bank import get_bank

    chat = conversation()
    mock_llm.queued_bot_messages.append("The Plus account costs £12 a month.")
    first = await chat.say("how much is the plus account a month")
    assert first.reply.startswith(NOT_SURE)
    assert chat.state["pending_action"] == "open_ticket"
    await chat.say("yes")
    assert len(get_bank().tickets("C001", "C001")) == 1


async def test_tool_figures_pass_the_number_check(conversation):
    result = await conversation().say("what's my balance")
    assert "£1,243.56" in result.reply
    assert "output:check numbers" in result.fired


async def test_fixed_messages_skip_output_rails(conversation):
    result = await conversation().say("hello")
    assert not any(r.startswith("output:") for r in result.fired)


async def test_llm_ticket_offer_can_be_accepted(conversation):
    """When the LLM itself says it doesn't know and offers a ticket, "yes" opens one."""
    from mock_bank import get_bank

    chat = conversation()
    first = await chat.say("What's your mortgage rate?")
    assert "support ticket" in first.reply
    assert "output:track ticket offer" in first.fired
    assert chat.state["pending_action"] == "open_ticket"
    done = await chat.say("yes")
    assert "LDG-" in done.reply
    assert len(get_bank().tickets("C001", "C001")) == 1


def test_offers_ticket_detector():
    from app.safety.output_checks import offers_ticket

    assert offers_ticket("Would you like me to open a support ticket?")
    # Offer and question in separate sentences, as the live model wrote it in the demo.
    assert offers_ticket(
        "I'm not sure about mortgage rates, so I won't guess. I can open a support ticket and "
        "someone from our team will get back to you. Would you like me to do that?"
    )
    assert not offers_ticket("You can open a ticket in the app.")
    assert not offers_ticket("I can open a ticket if needed. What else can I help with?")
    assert not offers_ticket("Done. I've opened support ticket LDG-1001.")


async def test_self_check_output_skips_only_exact_tool_text(rails):
    from nemoguardrails.llm.taskmanager import LLMTaskManager

    from config.actions import ledgerly_self_check_output

    tool_text = "Your Everyday account ending 7310 has a balance of £1,243.56."
    # llm_task_manager=None would fail if the LLM check ran, so this proves it was skipped.
    assert (
        await ledgerly_self_check_output(
            llms={}, llm_task_manager=None, context={"tool_text": tool_text, "bot_message": tool_text}
        )
        is False
    )
    # Any other text still goes to the LLM check.
    blocked = await ledgerly_self_check_output(
        llms={},
        llm_task_manager=LLMTaskManager(rails.config),
        context={"tool_text": tool_text, "bot_message": tool_text + " You should invest in Bitcoin."},
        llm=rails.llm,
        config=rails.config,
    )
    assert blocked is True
