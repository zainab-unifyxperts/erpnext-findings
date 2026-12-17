"""Minimal read-only Slack client using the bot token stored in Mastermind Settings."""
import frappe
import requests

API = "https://slack.com/api/"
MAX_MESSAGES = 1000  # safety cap per poll


class SlackError(Exception):
	pass


def _get(method, token, **params):
	r = requests.get(API + method, headers={"Authorization": f"Bearer {token}"}, params=params, timeout=30)
	r.raise_for_status()
	data = r.json()
	if not data.get("ok"):
		raise SlackError(f"{method}: {data.get('error')}")
	return data


def token():
	t = frappe.get_single("Mastermind Settings").get_password("slack_bot_token", raise_exception=False)
	if not t:
		raise SlackError("Slack bot token is not set in Mastermind Settings")
	return t


def history(channel, oldest):
	"""All top-level messages newer than `oldest`, oldest first. Follows Slack pagination so a
	busy channel cannot silently skip messages between two polls."""
	tok, out, cursor = token(), [], None
	while len(out) < MAX_MESSAGES:
		params = {"channel": channel, "oldest": oldest, "limit": 200}
		if cursor:
			params["cursor"] = cursor
		data = _get("conversations.history", tok, **params)
		out += data["messages"]
		cursor = (data.get("response_metadata") or {}).get("next_cursor")
		if not data.get("has_more") or not cursor:
			break
	return sorted(out, key=lambda m: float(m["ts"]))


def collect_text(node):
	"""Slack sometimes keeps message text only in blocks/attachments; gather every text string."""
	out = []
	if isinstance(node, dict):
		for k, v in node.items():
			if k in ("text", "fallback") and isinstance(v, str):
				out.append(v)
			else:
				out += collect_text(v)
	elif isinstance(node, list):
		for v in node:
			out += collect_text(v)
	return out


def message_text(msg):
	text = msg.get("text") or ""
	if len(text.strip()) < 20:
		text = "\n".join(collect_text([msg.get("blocks", []), msg.get("attachments", [])])) or text
	return text
