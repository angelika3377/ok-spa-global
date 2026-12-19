"""Template groups stored beside the ok-script COCO annotations.

The template tab is owned by the installed ``ok-script`` package.  Keeping the
group index in a sidecar file lets this project add groups without changing the
COCO schema (or overwriting the user's annotations when the package is updated).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable

GROUPS_FILE = "template_groups.json"
GROUPS_VERSION = 1
MAX_GROUP_NAME_LENGTH = 40


class TemplateGroupError(ValueError):
    """Raised when a group operation would create an invalid or duplicate group.

    ``code`` and ``params`` let the UI show a localized message without parsing
    the English diagnostic kept in ``str(error)`` for logs and callers.
    """

    def __init__(self, message: str, code: str = "invalid", *params: object):
        super().__init__(message)
        self.code = code
        self.params = params


def groups_path_for_coco(coco_path: str | os.PathLike[str]) -> Path:
    return Path(coco_path).with_name(GROUPS_FILE)


def _display_name(value: str | os.PathLike[str]) -> str:
    return os.path.basename(os.fspath(value))


def _key(value: str | os.PathLike[str]) -> str:
    return _display_name(value).casefold()


def validate_group_name(name: str) -> str:
    if not isinstance(name, str):
        raise TemplateGroupError("Group name must be text.", "name_not_text")
    name = name.strip()
    if not name:
        raise TemplateGroupError("Group name cannot be empty.", "empty_name")
    if len(name) > MAX_GROUP_NAME_LENGTH:
        raise TemplateGroupError(
            f"Group name cannot exceed {MAX_GROUP_NAME_LENGTH} characters.",
            "name_too_long",
            MAX_GROUP_NAME_LENGTH,
        )
    if any(ord(char) < 32 for char in name):
        raise TemplateGroupError("Group name cannot contain control characters.", "control_chars")
    return name


class TemplateGroupBook:
    """A small, atomically saved name -> image-members index.

    Image keys are basenames (matching COCO ``file_name`` and
    :func:`ok.core.template_store.filename_key`).  Group names are
    case-insensitively unique; repeated assignments move an image rather than
    duplicating it.
    """

    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path)
        self._groups: dict[str, list[str]] = {}
        # casefolded image basename -> canonical group name.  It is rebuilt on
        # load and kept in sync by every mutation so filtering does not scan
        # every group and every member for each image.
        self._by_image: dict[str, str] = {}
        self.load()

    @classmethod
    def for_coco(cls, coco_path: str | os.PathLike[str]) -> "TemplateGroupBook":
        return cls(groups_path_for_coco(coco_path))

    def load(self) -> None:
        """Load the sidecar; a missing or malformed file means no assignments."""
        self._groups = {}
        self._by_image = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return
        raw_groups = data.get("groups") if isinstance(data, dict) else None
        if not isinstance(raw_groups, dict):
            return
        for raw_name, raw_images in raw_groups.items():
            try:
                name = validate_group_name(raw_name)
            except TemplateGroupError:
                continue
            if self._find_name(name) is not None:
                continue
            images: list[str] = []
            if isinstance(raw_images, list):
                seen: set[str] = set()
                for raw_image in raw_images:
                    if not isinstance(raw_image, str):
                        continue
                    image = _display_name(raw_image)
                    key = image.casefold()
                    # The sidecar is user-editable.  If an older or hand-edited
                    # file lists one image in several groups, keep the first
                    # group (the same answer group_of() used to return).
                    if not image or key in seen or key in self._by_image:
                        continue
                    seen.add(key)
                    images.append(image)
            self._groups[name] = images
            for image in images:
                self._by_image[image.casefold()] = name

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": GROUPS_VERSION, "groups": self._groups}
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temporary, self.path)

    def _find_name(self, name: str) -> str | None:
        key = name.casefold()
        for existing in self._groups:
            if existing.casefold() == key:
                return existing
        return None

    def groups(self) -> list[str]:
        return list(self._groups)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self._find_name(name.strip()) is not None

    def members(self, group: str) -> list[str]:
        name = self._existing(group)
        return list(self._groups[name])

    def group_of(self, image: str | os.PathLike[str]) -> str | None:
        return self._by_image.get(_key(image))

    def _existing(self, group: str) -> str:
        name = self._find_name(group.strip()) if isinstance(group, str) else None
        if name is None:
            raise TemplateGroupError(f"Unknown group: {group!r}", "unknown_group", group)
        return name

    def create_group(self, name: str) -> str:
        clean = validate_group_name(name)
        existing = self._find_name(clean)
        if existing is not None:
            raise TemplateGroupError(f"Group already exists: {existing}", "duplicate_group", existing)
        self._groups[clean] = []
        self.save()
        return clean

    def rename_group(self, group: str, new_name: str) -> str:
        old = self._existing(group)
        clean = validate_group_name(new_name)
        existing = self._find_name(clean)
        if existing is not None and existing != old:
            raise TemplateGroupError(f"Group already exists: {existing}", "duplicate_group", existing)
        if existing == old and clean == old:
            return old
        replacement: dict[str, list[str]] = {}
        for name, images in self._groups.items():
            replacement[clean if name == old else name] = images
        self._groups = replacement
        for image in self._groups[clean]:
            self._by_image[image.casefold()] = clean
        self.save()
        return clean

    def delete_group(self, group: str) -> None:
        name = self._existing(group)
        for image in self._groups.pop(name):
            self._by_image.pop(image.casefold(), None)
        self.save()

    def assign(self, image: str | os.PathLike[str], group: str | None) -> None:
        image_name = _display_name(image)
        if not image_name:
            raise TemplateGroupError("Image name cannot be empty.", "empty_image_name")
        target = None if group is None else self._existing(group)
        key = image_name.casefold()
        changed = False
        previous = self._by_image.get(key)
        if previous is not None:
            images = self._groups[previous]
            kept = [item for item in images if item.casefold() != key]
            if len(kept) != len(images):
                images[:] = kept
                changed = True
            del self._by_image[key]
        if target is not None:
            self._groups[target].append(image_name)
            self._by_image[key] = target
            changed = True
        if changed:
            self.save()

    def unassign(self, image: str | os.PathLike[str]) -> None:
        self.assign(image, None)

    def remove_image(self, image: str | os.PathLike[str]) -> None:
        self.unassign(image)

    def prune(self, existing_images: Iterable[str | os.PathLike[str]]) -> None:
        existing = {_key(image) for image in existing_images}
        for key in list(self._by_image):
            if key not in existing:
                del self._by_image[key]
        changed = False
        for images in self._groups.values():
            kept = [item for item in images if item.casefold() in existing]
            if len(kept) != len(images):
                images[:] = kept
                changed = True
        if changed:
            self.save()
