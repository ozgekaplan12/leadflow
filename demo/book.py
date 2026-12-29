"""Sends one signed Cal.com event to WF8b, as if the interested person had picked a time. For the demo only."""
import hashlib
import hmac
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone

start = (datetime.now(timezone.utc) + timedelta(days=7)).replace(hour=9, minute=0, second=0, microsecond=0)
body = json.dumps({"triggerEvent": "BOOKING_CREATED", "payload": {
    "uid": "demo-booking-1", "startTime": start.isoformat(), "attendees": [{"email": "emre.numune@sample-juice.example"}]}}).encode()
signature = hmac.new(os.environ.get("CAL_WEBHOOK_SECRET", "demo-secret").encode(), body, hashlib.sha256).hexdigest()
request = urllib.request.Request(os.environ.get("N8N_URL", "http://localhost:5678") + "/webhook/leadflow-cal", body,
                                 {"Content-Type": "application/json", "X-Cal-Signature-256": signature})
print(urllib.request.urlopen(request, timeout=20).read().decode())
