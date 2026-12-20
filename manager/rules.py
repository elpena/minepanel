import ipaddress


def parse_entries(values: list[str]) -> list[str]:
    result = []
    seen = set()
    for raw in values:
        item = str(raw).strip()
        if not item:
            continue
        if '-' in item and '/' not in item:
            parts = item.split('-', 1)
            start = ipaddress.ip_address(parts[0].strip())
            end = ipaddress.ip_address(parts[1].strip())
            if start.version != end.version:
                raise ValueError('IP range endpoints must be the same IP version')
            if start > end:
                raise ValueError('IP range start must not exceed end')
            nets = [str(net) for net in ipaddress.summarize_address_range(start, end)]
        else:
            nets = [str(ipaddress.ip_network(item, strict=False))]
        for net in nets:
            if net not in seen:
                seen.add(net)
                result.append(net)
                if len(result) > 1024:
                    raise ValueError('Too many network rule entries (max 1024)')
    return result


def effective_rules(server: dict, global_: dict) -> dict:
    s_allow = list((server or {}).get('allow') or [])
    s_deny = list((server or {}).get('deny') or [])
    g_allow = list((global_ or {}).get('allow') or [])
    g_deny = list((global_ or {}).get('deny') or [])
    deny = []
    seen = set()
    for entry in g_deny + s_deny:
        if entry not in seen:
            seen.add(entry)
            deny.append(entry)
    allow = s_allow if s_allow else g_allow
    return {'allow': allow, 'deny': deny}
