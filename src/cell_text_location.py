"""Locate source cell cards by section and logical-card boundaries, never by substring."""
import re
from mcnp_syntax import scan_cards

def cell_line_range(text,source_id):
    _,cards=scan_cards(text);matches=[];lines=text.splitlines()
    for index,(section,start,card) in enumerate(cards):
        token=card.split()[0]
        if section!=0 or not token.isdigit() or int(token)!=source_id:continue
        end=cards[index+1][1]-1 if index+1<len(cards) else len(lines)
        # A following comment/section separator is not part of this cell card.
        while end>start:
            raw=lines[end-1]
            if raw.split('$',1)[0].strip() and not re.match(r'^\s{0,4}[cC](?:\s|$)',raw):break
            end-=1
        matches.append((start-1,end-1))
    if len(matches)>1:raise ValueError(f'存在重复的栅元编号 {source_id}，无法唯一定位')
    return matches[0] if matches else None
