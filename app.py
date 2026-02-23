from flask import Flask, render_template, request, jsonify, redirect, url_for
import time
import math

app = Flask(__name__)

# In-memory queue store
queue = []
served_history = []  # list of service durations
counter = 0

# --- AI Model: Linear Priority Score ---
# Priority score = base_priority + urgency_weight - wait_penalty
# This ensures elderly/disabled get higher priority but general users
# aren't starved (their score increases over time).

BASE_SERVICE_TIME = 3.0  # minutes per person (baseline)

def compute_priority(entry, current_time):
    """
    Linear model to compute dynamic priority score.
    Higher score = served sooner.

    Components:
      - category_score: elderly/disabled = 10, general = 0
      - wait_bonus: +1 per minute waited (anti-starvation)
      - urgency_factor: hand-crafted linear weight
    """
   
    wait_seconds = current_time - entry["join_time"]
    category_score = 10 if entry["category"] in ("elderly", "disabled") else 0
    starvation_bonus = wait_seconds * (0.05 if category_score > 0 else 0.3)
    return category_score + starvation_bonus

def estimate_wait_time(position_in_sorted, current_time):
    """
    AI estimated wait time using linear regression on historical service times.
    Falls back to BASE_SERVICE_TIME if no history.
    """
    if len(served_history) >= 3:
        # Simple linear regression: predict next service time
        n = len(served_history[-10:])  # last 10 samples
        recent = served_history[-10:]
        avg = sum(recent) / n
        # Trend: slope of linear fit
        x_mean = (n - 1) / 2
        numerator = sum((i - x_mean) * (v - avg) for i, v in enumerate(recent))
        denominator = sum((i - x_mean) ** 2 for i in range(n))
        slope = numerator / denominator if denominator != 0 else 0
        predicted_service = max(0.5, avg + slope * n)  # minutes
    else:
        predicted_service = BASE_SERVICE_TIME

    estimated = position_in_sorted * predicted_service
    return round(estimated, 1)

def get_sorted_queue():
    now = time.time()
    scored = [(compute_priority(e, now), e) for e in queue]
    scored.sort(key=lambda x: x[0], reverse=True)
    return [e for _, e in scored]

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/queue", methods=["GET"])
def get_queue():
    sorted_q = get_sorted_queue()
    now = time.time()
    result = []
    for pos, entry in enumerate(sorted_q):
        wait = estimate_wait_time(pos, now)
        result.append({
            "id": entry["id"],
            "name": entry["name"],
            "category": entry["category"],
            "position": pos + 1,
            "wait_minutes": wait,
            "join_time": entry["join_time"]
        })
    return jsonify(result)

@app.route("/api/add", methods=["POST"])
def add_to_queue():
    global counter
    data = request.json
    name = data.get("name", "").strip()
    category = data.get("category", "general")
    if not name:
        return jsonify({"error": "Name is required"}), 400
    if category not in ("general", "elderly", "disabled"):
        category = "general"
    counter += 1
    entry = {
        "id": counter,
        "name": name,
        "category": category,
        "join_time": time.time()
    }
    queue.append(entry)
    return jsonify({"success": True, "id": counter})

@app.route("/api/serve", methods=["POST"])
def serve_next():
    if not queue:
        return jsonify({"error": "Queue is empty"}), 400
    sorted_q = get_sorted_queue()
    next_entry = sorted_q[0]
    service_duration = (time.time() - next_entry["join_time"]) / 60.0
    served_history.append(service_duration)
    queue.remove(next_entry)
    return jsonify({"served": next_entry["name"], "category": next_entry["category"]})

@app.route("/api/remove/<int:user_id>", methods=["DELETE"])
def remove_from_queue(user_id):
    global queue
    original_len = len(queue)
    queue = [e for e in queue if e["id"] != user_id]
    if len(queue) < original_len:
        return jsonify({"success": True})
    return jsonify({"error": "User not found"}), 404

@app.route("/api/stats", methods=["GET"])
def stats():
    total = len(queue)
    elderly = sum(1 for e in queue if e["category"] == "elderly")
    disabled = sum(1 for e in queue if e["category"] == "disabled")
    general = total - elderly - disabled
    avg_service = round(sum(served_history[-10:]) / len(served_history[-10:]), 1) if served_history else BASE_SERVICE_TIME
    return jsonify({
        "total": total,
        "general": general,
        "elderly": elderly,
        "disabled": disabled,
        "avg_service_time": avg_service,
        "total_served": len(served_history)
    })

if __name__ == "__main__":
    app.run(debug=True, port=5000)
