
class ToolValidator:
    def __init__():
        pass


    def validate_args(args: dict[str, Any], schema: dict) -> tuple[bool, list[str]]:
        """
        Validates *args* against a tool's JSON-Schema function spec. 
        ``schema`` is the inner {"type", "properties"} dict.
        Returns ``(ok, errors)``
        """

        errs: list[str] = []

        # Top-level args type check.
        expected = schema.get("type", "object") # by defaut the openai tool schema is object
        msg = _check_type(args, expected)
        if msg:
            return False, [msg]

        # required fields.
        required = schema.get("required", [])

        for field in required:
            if field not in args:
                errs.append(f"missing required field '{field}'")

        # properties fields and value check
        properties = schema.get("properties", {})

        for name, value in args.items():
            if name not in properties:
                # Extra unknown fields are reported (strict mode). The LLM
                # should not invent parameters the schema doesn't list.
                errs.append(f"unknown filed '{name}'")
                continue
            
            errs.append(_validate_value(value, properties[name], name))
        
        return (len(errs) == 0), errs



TOOL_VALIDATOR = ToolValidator(...)

