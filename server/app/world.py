"""Fun Room presence: who is standing where in a group's room, kept in memory while they are connected.

Ephemeral by design — nothing is stored. One entry per user per room (a person with the phone and the web
open is still one person in the room). When a user's last socket closes, `hub` tells us and they leave every
room. (With several server processes this would move to Redis, like the hub itself.)"""

import asyncio
import logging

log = logging.getLogger("hey.world")

EMOTES = frozenset({"idle", "wave", "cheer", "dance", "hello", "sit"})


def _coord(v) -> float | None:
    """A coordinate is a number in 0..1 (bool is not a number here)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    if f != f or not 0.0 <= f <= 1.0:  # NaN or out of range
        return None
    return round(f, 4)


class World:
    def __init__(self) -> None:
        self.rooms: dict[str, dict[str, dict]] = {}  # group_id -> user_id -> entry
        self.lock = asyncio.Lock()

    async def set(self, group_id: str, user: dict, x: float, y: float, emote: str) -> dict:
        """Puts (or moves) a user in a room. `user` carries id, name, has_avatar, verified."""
        entry = {"id": user["id"], "name": user["name"], "has_avatar": bool(user.get("has_avatar")), "verified": bool(user.get("verified")), "x": x, "y": y, "emote": emote}
        async with self.lock:
            self.rooms.setdefault(group_id, {})[user["id"]] = entry
        return dict(entry)

    def in_room(self, group_id: str, user_id: str) -> bool:
        return user_id in self.rooms.get(group_id, {})

    def users(self, group_id: str) -> list[dict]:
        return [dict(e) for e in self.rooms.get(group_id, {}).values()]

    def user_ids(self, group_id: str) -> list[str]:
        return list(self.rooms.get(group_id, {}).keys())

    async def remove(self, group_id: str, user_id: str) -> bool:
        """Returns True if the user was in that room."""
        async with self.lock:
            room = self.rooms.get(group_id)
            if not room or user_id not in room:
                return False
            del room[user_id]
            if not room:
                self.rooms.pop(group_id, None)
            return True

    async def remove_everywhere(self, user_id: str) -> list[str]:
        """Takes the user out of every room (last socket closed, account gone). Returns the rooms they left."""
        async with self.lock:
            left = [gid for gid, room in self.rooms.items() if user_id in room]
            for gid in left:
                self.rooms[gid].pop(user_id, None)
                if not self.rooms[gid]:
                    self.rooms.pop(gid, None)
        return left


world = World()
