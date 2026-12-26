"""Automation-facing current speaker context and opt-in family projection.

MQTT/HA attributes are shared, not confidential storage or authorization.
Publish only globally opted-in values. The native speaker context stays current-
speaker-only; the separate standalone projection requires explicit opt-in.
Never export aliases or notes. Family sharing is reserved for scoped AI lookup.
"""
import logging

import family_descriptor as family
import family_preferences as preferences

LOG = logging.getLogger("speakerid.context")


def empty_context():
    return {"display_name": None, "preferences": {}}


def published_preferences(definitions, retired, assignments):
    """Common publication filter; never export assignment metadata."""
    published = {}
    if not isinstance(assignments, dict):
        return published
    for key, spec in definitions.items():
        if (not preferences.KEY.fullmatch(key) or key in retired
                or not isinstance(spec, dict) or spec.get("id") != key
                or spec.get("publish") is not True):
            continue
        kind, domain = spec.get("kind"), spec.get("domain")
        if kind not in ("entity", "area", "string") or not isinstance(domain, str):
            continue
        if domain and (kind != "entity" or not preferences.KEY.fullmatch(domain)):
            continue
        assignment = assignments.get(key)
        if not isinstance(assignment, dict):
            continue
        # Family sharing is independent of native automation publication.
        value = assignment.get("value")
        if preferences.valid_target(spec, value):
            published[key] = value
    return published


def family_snapshot():
    """Standalone, explicitly opted-in HA projection, independent of voice."""
    try:
        data = family.load()
        if data.get("standalone_ha_access") is not True:
            return {"status": "disabled", "persons": {}}
        definitions, retired = preferences.catalog(data)
        persons = {}
        for person in data["persons"]:
            values = published_preferences(definitions, retired, person.get("preferences", {}))
            if values:
                persons[person["id"]] = values
        return {"status": "ready", "persons": persons}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"status": "error", "persons": {}}


def automation_context(speaker_id):
    """Read the current atomic descriptor snapshot; never cache a prior speaker.

    No HA network calls here. Consumers must check target existence and freshness.
    On a broken registry return neutral attributes without changing recognition.
    """
    context = empty_context()
    if not family.valid_id(speaker_id):
        return context
    try:
        # Atomic replace makes reading without the edit lock safe. The edit
        # lock may be held during a HA discovery request; do not wait for it.
        data = family.load()
        definitions, retired = preferences.catalog(data)
        person = next((p for p in data["persons"] if p["id"] == speaker_id), None)
        if person is None:
            return context
        policy = person.get("speaker_id")
        if not isinstance(policy, dict) or policy.get("enabled") is not True:
            return context
        assignments = person.get("preferences", {})
        if not isinstance(assignments, dict):
            return context
        context["display_name"] = person["display_name"]
        context["preferences"] = published_preferences(definitions, retired, assignments)
        return context
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # Never leak registry contents or interrupt recognition on corruption.
        LOG.warning("Family context unavailable; publishing neutral attributes")
        return empty_context()
