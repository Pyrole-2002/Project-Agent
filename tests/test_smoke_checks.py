"""Tests for the bake-off's graders: each must accept a right answer and reject wrong ones.

A grader that always says "pass" would print a perfect table for every model, so the graders
themselves need tests. (This is "test the tests", and the same idea applies to evals later.)
"""

import json

import pytest

from ap_agent.llm import ToolCall
from scripts import smoke_test as st
from tests.fakes import make_response


def call(name: str, /, **arguments):
    """A reply that makes one tool call."""
    raw = json.dumps(arguments)
    return make_response(
        None, tool_calls=[ToolCall(id="1", name=name, arguments=arguments, raw_arguments=raw)]
    )


def messy_answer(**changes):
    """A correct answer to the messy-invoice check, with some fields changed."""
    data = {
        "vendor": "Northwind Industrial Supply Co.",
        "invoice_number": "NW-2024-0091",
        "po_number": None,
        "lines": [
            {"description": "Bearings", "quantity": 40, "unit_price": 12.5},
            {"description": "Belt", "quantity": 6, "unit_price": 1310.25},
        ],
        "total": 8361.5,
    }
    data.update(changes)
    return make_response(json.dumps(data))


def call_twice(name: str, /, **arguments):
    """A reply that makes the same tool call two times."""
    once = call(name, **arguments)
    return make_response(None, tool_calls=once.tool_calls * 2)


def call_plus_extra(name: str, /, **arguments):
    """A reply that makes the call, and also calls a tool nobody asked for."""
    extra = call("lookup_vendor", name="Acme")
    return make_response(None, tool_calls=call(name, **arguments).tool_calls + extra.tool_calls)


def talk_and_call(name: str, /, **arguments):
    """A reply that answers in words AND calls a tool."""
    return make_response("An order.", tool_calls=call(name, **arguments).tool_calls)


RIGHT_ANSWERS = [
    (st.check_chat, make_response("Pong.")),
    (st.check_tool, call("get_purchase_order", po_number="PO-1001")),
    (st.check_pick_tool, call("check_bank_details", vendor_id="V-12", bank_account="DE-5540-0021")),
    (st.check_next_step, call("get_goods_receipts", po_number="PO-1001")),
    (st.check_no_tool, make_response("An order to buy goods.")),
    (st.check_json, make_response('{"vendor": "Acme Supplies Ltd", "total": 1250}')),
    (st.check_messy_json, messy_answer()),
]

WRONG_ANSWERS = [
    (st.check_chat, make_response("Sure! pong")),
    (st.check_tool, make_response("I would look up PO-1001.")),  # talks instead of calling
    (st.check_tool, call("get_purchase_order", po_number="1001")),  # changed the ID
    (st.check_tool, call_plus_extra("get_purchase_order", po_number="PO-1001")),
    (st.check_tool, call_twice("get_purchase_order", po_number="PO-1001")),
    (st.check_pick_tool, call("lookup_vendor", name="V-12")),  # wrong tool
    (st.check_pick_tool, call("check_bank_details", vendor_id="V-12", bank_account="DE5540")),
    (st.check_next_step, call("get_purchase_order", po_number="PO-1001")),  # repeats step 1
    (st.check_no_tool, call("get_purchase_order", po_number="PO-1001")),
    (st.check_no_tool, talk_and_call("get_purchase_order", po_number="PO-1001")),
    (st.check_no_tool, make_response("")),
    (st.check_json, make_response("The vendor is Acme.")),  # not JSON
    (st.check_json, make_response('{"vendor": "Acme", "total": 1025}')),  # wrong number
    (st.check_json, make_response('{"vendor": "Apex", "total": 1250}')),  # wrong vendor
    (st.check_json, make_response('{"vendor": "Acme", "total": "1250"}')),  # text, not number
    (st.check_json, make_response('{"vendor": "Acme", "total": 1250, "x": 1}')),  # extra field
    (st.check_messy_json, messy_answer(vendor="Southwind")),
    (st.check_messy_json, messy_answer(invoice_number="NW-2024-0019")),
    (st.check_messy_json, messy_answer(po_number="NW-2024-0091")),  # invented a PO number
    (st.check_messy_json, messy_answer(lines=[])),
    (st.check_messy_json, messy_answer(total=836150)),  # lost the decimal point
]


@pytest.mark.parametrize(("check", "reply"), RIGHT_ANSWERS)
def test_grader_accepts_right_answer(check, reply):
    assert check(reply) is True


@pytest.mark.parametrize(("check", "reply"), WRONG_ANSWERS)
def test_grader_rejects_wrong_answer(check, reply):
    assert check(reply) is False


def test_every_check_has_a_right_and_wrong_example():
    graders = {check for _, _, _, check in st.CHECKS}
    assert graders == {check for check, _ in RIGHT_ANSWERS}
    assert graders == {check for check, _ in WRONG_ANSWERS}
