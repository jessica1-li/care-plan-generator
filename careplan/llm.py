import os

import anthropic

from .prompts import PromptManager

PROMPT_NAME = "care_plan"


def prompt_variables(o):
    """Order fields -> template variables. Formatting choices live here, wording lives in the files."""
    return {
        "first_name": o.first_name,
        "last_name": o.last_name,
        "mrn": o.mrn,
        "dob": o.dob or "not provided",
        "weight": f"{o.weight_kg} kg" if o.weight_kg else "not provided",
        "allergies": o.allergies or "not provided",
        "provider_name": o.provider_name,
        "provider_npi": o.provider_npi,
        "primary_dx": o.primary_dx,
        "additional_dx": o.additional_dx or "none",
        "medication": o.medication,
        "medication_history": o.medication_history or "none",
        "records": o.records,
    }


def generate_care_plan(order, prompt_version=None):
    """Returns (care plan text, RenderedPrompt used, model id reported by the API)."""
    pm = PromptManager()  # re-reads config.yaml each call, so edits apply without a restart
    prompt = pm.render(PROMPT_NAME, prompt_variables(order), version=prompt_version)
    llm_cfg = pm.config["llm"]

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    msg = client.messages.create(
        model=os.environ.get("LLM_MODEL") or llm_cfg["model"],
        max_tokens=llm_cfg["max_tokens"],
        system=prompt.system,
        messages=[{"role": "user", "content": prompt.user}],
    )
    # The reply may start with a "thinking" block; keep only the text blocks.
    text = "".join(b.text for b in msg.content if b.type == "text")
    if msg.stop_reason == "max_tokens":
        text += "\n\n[WARNING: TRUNCATED - the model hit the token limit; this plan is incomplete]"
    return text, prompt, msg.model
