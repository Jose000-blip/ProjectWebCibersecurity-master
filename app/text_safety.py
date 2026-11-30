import re


_URL = re.compile(r"(?i)\bhttps?://[^\s<>\"']+")
_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?=$|[\s,;:!?)}\]]|\.(?!\d))")
_DOMAIN = re.compile(
    r"(?i)(?<![@\w/])(?:www\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}"
)


def defang_indicators(text: str) -> str:
    def neutralize_url(match: re.Match[str]) -> str:
        value = match.group()
        trailing = ""
        while value and value[-1] in ".,;:!?)]}":
            trailing = value[-1] + trailing
            value = value[:-1]
        value = re.sub(r"(?i)^https", "hxxps", value)
        value = re.sub(r"(?i)^http", "hxxp", value)
        return value.replace(".", "[.]") + trailing

    text = _URL.sub(neutralize_url, text)

    def neutralize_ip(match: re.Match[str]) -> str:
        address = match.group()
        octets = [int(part) for part in address.split(".")]
        return address.replace(".", "[.]") if all(part <= 255 for part in octets) else address

    text = _IP.sub(neutralize_ip, text)
    return _DOMAIN.sub(lambda match: match.group().replace(".", "[.]"), text)
