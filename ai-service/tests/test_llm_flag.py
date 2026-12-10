from services.llm.json_utils import llm_flag


def test_yes_and_no_in_any_form_the_model_writes():
    for value in (True, 1, "true", "Yes", " có ", "co", "1"):
        assert llm_flag(value) is True
    for value in (False, 0, "false", "No", "không", "khong", "0"):
        assert llm_flag(value) is False


def test_blank_or_unclear_stays_unknown():
    for value in (None, "", "maybe", "unknown"):
        assert llm_flag(value) is None
