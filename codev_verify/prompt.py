"""Generic text adapter for optional repair feedback."""


def generic_prompt(specification, candidate):
    return (
        "Revise the draft to satisfy the specification. "
        "Return one complete Verilog implementation in a single Verilog code fence."
        "\nSpecification:\n" + specification + "\nDraft:\n" + candidate
    )
