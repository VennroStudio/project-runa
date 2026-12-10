"""Coalesce overlapping Codex operations into visually complete desktop scenes."""
from collections import deque
import time

KINDS = ("research", "code", "computer", "paint", "inspect_image", "think")
SIDE_ACTIVITIES = ("research", "paint", "inspect_image")
SEARCH_OUTCOMES = ("found", "empty")
OUTCOMES = ("success", "failure", "cancelled", "unknown")


def chat_id(owner):
    return owner[-36:] if owner and owner.startswith("rollout-") else owner


class SearchSequence:
    """Hold brief selections long enough to read when tool results arrive together."""
    def __init__(self):
        self.steps = deque(maxlen=6)
        self.query = ''
        self.rows = []
        self.updated = 0

    def add(self, detail, now):
        stage = detail['stage']
        view = dict(detail)
        if stage in ('query', 'results'):
            query = view.get('query', '')
            if stage == 'query' or query != self.query:
                self.rows = []
            self.query = query
            if stage == 'results':
                self.rows = view.get('rows', [])
                view['rows'] = self.rows[:3]
        elif stage == 'open':
            selected = next((r for r in self.rows if r['url'] == view['url']), None)
            if selected:
                visible = self.rows[:3]
                if selected not in visible:
                    visible[-1] = selected
                view.update(rows=visible, selected=visible.index(selected), query=self.query)
        self.updated = now
        start = now
        if self.steps:
            last, previous = self.steps[-1]
            if previous == view:
                return
            dwell = {'query': .4, 'results': .55, 'open': 1.65, 'find': .65}
            start = max(start, last + dwell[previous['stage']])
        if start > now + 2.8:
            # Stay near current work during a burst rather than replaying a long backlog.
            self.steps.pop()
            start = max(now, self.steps[-1][0] + .55) if self.steps else now
        self.steps.append((start, view))

    def at(self, now):
        return next((view for start, view in reversed(self.steps) if start <= now), None)


class WorkScenes:
    def __init__(self, app):
        self.app = app
        self.suspended = False
        self.calls = {}
        self.coding = {}
        self.reading = {}
        self.searches = {}
        self.side_details = {}
        self.side_tail = {}
        self.layers = (False,False)
        self.caption = None
        self.recent = None
        self.showing = None
        self.target = None
        self.direction = None
        self.context = None
        self.outcomes = deque(maxlen=32)
        self.results_seen = deque(maxlen=256)
        self.finishing = None
        self.next_result = 0
        self.has_operated = False
        self.carry_cards = False
        self.hold_until = 0
        self.stow_until = 0
        self.think_until = 0
        self.thought_ends = {}

    def suspend(self, value):
        if self.suspended==value:return
        self.suspended=value
        if value:
            self.searches.clear()
            self.side_details.clear()
            self.side_tail.clear()
            self.outcomes.clear()
            self.finishing=self.recent=self.caption=None
            self.hold_until=self.stow_until=self.think_until=self.next_result=0
            self.showing=self.context=self.target=None
            self.has_operated=False
            self.carry_cards=False
            self.layers=(False,False)
            self.app.js("workLayers",False,False)
            self.app.js("work",None)
            self.app.walk.set_work(None)
        else:
            self.update(time.monotonic())

    def event(self, kind, token, started, target=None, lifetime=None):
        now = time.monotonic()
        if kind in ("think","thought_beat"):
            owner=chat_id(token.partition("/")[0])
            if kind=="thought_beat":
                # A very short thought may start and end in one database poll.
                # Avoid replaying one already shown by the live listener.
                if now-self.thought_ends.get(owner,-10)<1.8 or any(
                    c[0]=="think" and chat_id(c[3])==owner for c in self.calls.values()
                ):return
                kind,lifetime="think",1.65
                self.thought_ends[owner]=now
            elif not started:
                self.thought_ends[owner]=now
            self.thought_ends={key:end for key,end in self.thought_ends.items() if now-end<3}
        if kind == "side_detail":
            if not self.suspended and (token in self.calls or token in self.side_tail):
                # GTK caches the previous card by value. Hand it a new snapshot
                # when a result title or image arrives for a visible card.
                owner = token.partition('/')[0]
                if target.get('stage') in ('query', 'results', 'open', 'find'):
                    sequence = self.searches.setdefault(owner, SearchSequence())
                    if target['stage'] == 'results' and target.get('query') and sequence.query != target['query']:
                        sequence.add({'stage': 'query', 'query': target['query']}, now)
                    sequence.add(target, now)
                elif set(target) == {'query'} and owner in self.searches:
                    self.searches[owner].add({'stage': 'query', **target}, now)
                self.side_details[token] = {**self.side_details.get(token, {}),
                                            **{key: value for key, value in target.items() if value}}
            return
        if kind == "research_turn":
            if started:
                self.reading[token]=(token.partition("/")[0],now)
            else:
                ended=self.reading.pop(token,None)
                if ended and self.recent and (self.recent[0],self.recent[3])==("research",ended[0]):
                    self.recent=None
            if self.app.ready:self.update(now)
            return
        if kind == "code_turn":
            if started:
                self.coding[token] = (token.partition("/")[0], target, now)
            else:
                self.coding.pop(token, None)
            if self.app.ready:
                self.update(now)
            return
        if kind == "work_interrupted":
            prefix = token + "/"
            self.calls.pop(prefix+"thought",None)
            owner=token.partition("/")[0]
            self.searches.pop(owner, None)
            for t, (_, _, side_owner) in list(self.side_tail.items()):
                if side_owner == owner:
                    del self.side_tail[t]
                    self.side_details.pop(t, None)
            current_turns=(*self.reading,*self.coding)
            if self.context==owner and not any(k.startswith(owner+"/") and not k.startswith(prefix) for k in current_turns):
                self.hold_until=self.think_until=0
                if self.recent and self.recent[3]==owner:self.recent=None
            pending = (r for r in self.outcomes if not r[0].startswith(prefix) or r[2] == "cancelled")
            self.outcomes = deque(pending, maxlen=32)
            if self.finishing and self.finishing.startswith(prefix):
                self.finishing = None
                self.hold_until = self.next_result = 0
                self.recent = None
                if self.showing and not self.stow_until:
                    self.stow_until = now + 4
                    self.app.js("work", None)
            if self.app.ready:self.update(now)
            return
        if kind in ("test_result", "search_result"):
            if self.suspended:return
            allowed = OUTCOMES if kind == "test_result" else SEARCH_OUTCOMES
            owner=token.partition("/")[0]
            if kind=="search_result" and any(v[0]==owner for v in self.coding.values()):
                return
            if target in allowed and token not in self.results_seen:
                self.results_seen.append(token)
                prop = "research" if kind == "search_result" else "code"
                self.outcomes.append((token, prop, target))
                if self.app.ready:
                    self.update(now)
            return
        if kind not in KINDS:
            return
        if started:
            if kind!="think":self.recent = None
            owner = token.partition("/")[0]
            if kind == "paint" and not any(c[0] == kind and c[3] == owner for c in self.calls.values()):
                for old, (activity, _, context) in list(self.side_tail.items()):
                    if activity == kind and context == owner:
                        self.side_tail.pop(old)
                        self.side_details.pop(old, None)
            expiry=None if lifetime is None and kind=="paint" else now+(900 if lifetime is None else lifetime)
            self.calls[token] = (kind, target, expiry, token.partition("/")[0])
        else:
            call = self.calls.pop(token, None)
            if call and call[0] in SIDE_ACTIVITIES and not self.suspended:
                has_result = call[0] in ("paint", "inspect_image") and self.side_details.get(token, {}).get("path")
                self.side_tail[token] = (call[0], now + (8 if has_result else 3.2), call[3])
            if call and call[0]=="think" and self.showing=="think":
                self.think_until=now+1.15
            secondary_search=call and call[0]=="research" and any(v[0]==call[3] for v in self.coding.values())
            if call and call[0]!="think" and not secondary_search and all(c[0]=="think" for c in self.calls.values()):
                self.recent = (call[0], call[1], now, call[3])
        if self.app.ready:
            self.update(now)

    def preferred(self, now):
        for owner, sequence in list(self.searches.items()):
            if now - sequence.updated > 120 and not any(r[0] == owner for r in self.reading.values()):
                del self.searches[owner]
        for token, call in list(self.calls.items()):
            if call[2] is not None and now >= call[2]:
                del self.calls[token]
                self.side_details.pop(token, None)
        self.coding = {k:v for k,v in self.coding.items() if now-v[2] < 1800}
        self.reading = {k:v for k,v in self.reading.items() if now-v[1] < 1800}
        preview=self.calls.get("local-preview")
        if preview:
            return preview[0], preview[1], preview[3]
        calls = [c for c in self.calls.values() if c[0]!="think"]
        if calls:
            # Keep the canvas out across concurrent tools until the last generation ends.
            chosen = next((c for c in calls if c[0]=="paint"),None)
            if chosen is None:
                chosen = next((c for c in reversed(calls) if c[0]=="computer"),calls[-1])
            if chosen[0] in SIDE_ACTIVITIES and (any(v[0]==chosen[3] for v in self.coding.values())
                    or any(c[0]=="code" and c[3]==chosen[3] for c in calls)):
                return "code",None,chosen[3]
            return chosen[0], chosen[1], chosen[3]
        # Commands and reasoning are interleaved within the same coding turn.
        # Release orphaned sessions too (for example after Codex crashes).
        if self.recent and self.recent[0]=="computer" and now-self.recent[2]<8:
            return self.recent[0],self.recent[1],self.recent[3]
        if self.reading:
            return "research",None,next(reversed(self.reading.values()))[0]
        if self.coding:
            return "code", None, next(reversed(self.coding.values()))[0]
        for token, (kind, deadline, owner) in reversed(self.side_tail.items()):
            if kind in ("paint", "inspect_image") and now < deadline and self.side_details.get(token, {}).get("path"):
                return kind, None, owner
        if self.recent:
            kind, target, ended, context = self.recent
            if now-ended < (1.3 if kind==self.showing else 4):
                return kind, target, context
            self.recent = None
        if self.calls:
            return "think", None, next(reversed(self.calls.values()))[3]
        if self.showing == "think" and now < self.think_until:
            return "think", None, self.context
        return None, None, None

    def side_screens(self, now):
        for token, (_, deadline, _) in list(self.side_tail.items()):
            if now >= deadline:
                del self.side_tail[token]
                if token not in self.calls:
                    self.side_details.pop(token, None)
        if self.suspended or self.stow_until or self.showing not in ("code", *SIDE_ACTIVITIES):
            return ()
        if not (self.has_operated or self.carry_cards):
            return ()
        # A wrapper and a typed tool item can describe the same operation.
        # Keep at most one search and one image screen. Prefer a live item,
        # retaining metadata briefly when the more detailed event finishes first.
        active = [(t, c[0]) for t, c in self.calls.items() if c[3] == self.context and c[0] in SIDE_ACTIVITIES]
        tail = [(t, c[0]) for t, c in self.side_tail.items() if c[2] == self.context]
        cards = []
        for kinds in (("research",), ("paint", "inspect_image")):
            matches = [(token, kind) for token, kind in tail + active if kind in kinds]
            if matches:
                token, kind = matches[-1]
                detail = self.side_details.get(token) or next((self.side_details[t] for t, k in reversed(matches)
                          if k == kind and self.side_details.get(t)), {})
                if kind == "research" and self.context in self.searches:
                    detail = self.searches[self.context].at(now) or detail
                cards.append((kind, detail))
            elif self.showing in kinds:
                sequence = self.searches.get(self.context) if self.showing == "research" else None
                cards.append((self.showing, (sequence.at(now) if sequence else None) or {}))
        return tuple(cards)

    @property
    def uses_dance_hands(self):
        return bool(self.coding or self.reading or self.calls)

    def update(self, now):
        if self.suspended:
            if self.uses_dance_hands:
                self.app.leisure.yield_to_work()
            return
        kind, target, context = self.preferred(now)
        if self.stow_until:
            if kind and self.showing==kind and self.context==context and not self.finishing:
                self.stow_until=0
                self.has_operated=False
                self.app.js("work",kind,context,self.app.work_portal_side(),getattr(self.app,"work_compact",False) is True)
            elif now < self.stow_until:
                return
            else:self.stowed()
        if self.finishing and now >= self.next_result:
            self.finishing = None
        if self.outcomes and now >= self.next_result:
            token, prop, outcome = self.outcomes[0]
            owner = token.partition("/")[0]
            if outcome in ("failure", "cancelled", "unknown"):
                if not kind or (self.showing == "code" and self.context == owner):
                    self.app.js("workResult", outcome)
                    self.outcomes.popleft()
                    self.next_result = now + 1.8
            else:
                # A result owns its prop and chat. Let parallel tools finish
                # before setting it up, including a test with no prior edit.
                if kind in (None, "think") or (kind == prop and context == owner):
                    kind, target, context = prop, None, owner
                    if self.showing == prop and self.context == owner and self.has_operated:
                        self.app.js("workFinish", outcome)
                        self.outcomes.popleft()
                        self.finishing = token
                        self.hold_until = self.next_result = now + 2.15
        if self.finishing and kind in (None, "think"):
            kind, target, context = self.showing, self.target, self.context
        if kind == "code":
            status = next(((label, token) for token, (owner, label, _) in reversed(self.coding.items())
                           if owner == context), None)
            if status is None:
                status = self.caption if self.showing == "code" and self.context == context else None
            status = status or ("Coding", context)
            if status != self.caption:
                self.caption = status
                self.app.js("workCaption", *status)
            if self.showing == "code" and not self.outcomes:
                self.context = context
        else:
            self.caption = None
        # Reasoning logs identify a chat by UUID; tool events use its rollout filename.
        active={c[0] for c in self.calls.values() if chat_id(c[3])==chat_id(context)}
        layers=(bool(kind and kind!="think" and "think" in active),
                bool(kind and kind!="research" and "research" in active))
        if self.showing and chat_id(context)!=chat_id(self.context):
            layers=(False,False)
        if layers!=self.layers:
            self.layers=layers
            self.app.js("workLayers",*layers)
        if kind == self.showing and (kind not in ("research", "code") or context == self.context):
            if kind and target != self.target:
                self.target = target
                self.app.walk.set_work(kind,target)
            return
        desk_kinds = ("code", *SIDE_ACTIVITIES)
        same_desk = (chat_id(self.context)==chat_id(context) and
                     self.showing in (*desk_kinds,"think") and kind in desk_kinds)
        if self.showing and not same_desk:
            if self.showing!="think" and kind in (None,"think") and now < self.hold_until:
                return
            self.finishing = None
            self.stow_until = now+4
            self.app.js("work",None)
        elif kind:
            self.carry_cards = same_desk and (self.has_operated or self.carry_cards)
            self.showing, self.target, self.context = kind, target, context
            self.has_operated = False
            # Give a seated character time to stand, or move to the other monitor.
            self.hold_until = now+12
            self.app.walk.set_work(kind,target)
            side = self.app.work_portal_side()
            self.app.js("work",kind,context,side,getattr(self.app,"work_compact",False) is True)

    def operating(self, kind):
        if self.showing==kind and not self.stow_until:
            now=time.monotonic()
            preview=self.calls.get("local-preview")
            if kind=="computer" and preview and preview[0]==kind and not self.has_operated:
                self.calls["local-preview"]=(kind,preview[1],now+32,preview[3])
            self.has_operated=True
            self.carry_cards=False
            self.hold_until=now+1.6

    def stowed(self):
        if self.stow_until:
            self.stow_until=0
            self.showing=self.target=self.direction=self.context=None
            self.has_operated=False
            self.carry_cards=False
            self.app.walk.set_work(None)

    @property
    def stage(self):
        if self.stow_until:
            return "returning"
        if self.showing:
            return "working" if self.has_operated else "preparing"
        return "idle"

    def aim(self, px, py, wx, wy, w, h):
        if self.showing!="computer":
            return
        x,y = self.target if self.target is not None else (px,py)
        dx,dy=x-(wx+w*.5),wy+h*.31-y
        scale=max(h*.35,abs(dx),abs(dy))
        direction=(round(dx/scale,2),round(dy/scale,2))
        if direction!=self.direction:
            self.direction=direction
            self.app.js("workAim",*direction)
