"""Scheduled job: copy new Slack messages from the Master Mind channel into Mastermind Slack Message."""
import datetime
import time

import frappe
from frappe.utils import convert_utc_to_system_timezone, now_datetime

from erpnext_findings.mastermind import slack

BACKFILL_SECONDS = 3 * 24 * 3600  # first poll only looks back 3 days


def poll_slack():
	s = frappe.get_single("Mastermind Settings")
	if not s.enable_slack_polling or not s.slack_channel_id:
		return
	# Slack timestamps have exactly 6 decimals; a longer float makes conversations.history return nothing.
	oldest = "%.6f" % float(s.last_processed_timestamp or (time.time() - BACKFILL_SECONDS))
	try:
		msgs = slack.history(s.slack_channel_id, oldest)
	except Exception as e:
		frappe.db.set_single_value(
			"Mastermind Settings",
			{"last_poll_at": now_datetime(), "last_poll_status": "Failed", "last_poll_error": str(e)[:500]},
		)
		frappe.db.commit()
		frappe.log_error(title="Mastermind Slack poll failed")
		return

	terms = [t.strip().lower() for t in (s.message_filter or "").split(",") if t.strip()]

	newest = oldest
	for m in msgs:
		newest = m["ts"]  # the cursor moves past skipped messages too
		text = slack.message_text(m)
		if not text.strip():
			continue
		if terms and not any(t in text.lower() for t in terms):
			continue
		if frappe.db.exists("Mastermind Slack Message", {"slack_message_ts": m["ts"]}):
			continue
		frappe.get_doc(
			{
				"doctype": "Mastermind Slack Message",
				"slack_message_ts": m["ts"],
				"thread_ts": m.get("thread_ts") or "",
				"channel_id": s.slack_channel_id,
				"message_datetime": convert_utc_to_system_timezone(
					datetime.datetime.utcfromtimestamp(float(m["ts"]))
				).replace(tzinfo=None),
				"message_text": text,
				"processing_status": "Pending",
			}
		).insert(ignore_permissions=True)

	# Advance the cursor only after every row above is saved.
	frappe.db.set_single_value(
		"Mastermind Settings",
		{
			"last_processed_timestamp": newest,
			"last_poll_at": now_datetime(),
			"last_poll_status": "Success",
			"last_poll_error": "",
		},
	)
	frappe.db.commit()