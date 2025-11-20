#!/bin/bash

# Check if run_id arguments are provided
if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <run_id> <db_uuid>"
    echo "Example: $0 2 0dc28e3a-ff2b-46aa-bd4f-65401dcf6d80"
    exit 1
fi

RUN_ID=$1
DB_UUID=$2

TRACE_FILE="extracted_runs/task_200/grok-4/${RUN_ID}/result.json"
DB_FILE="extracted_runs/task_200/grok-4/${RUN_ID}/jira_mcp_${DB_UUID}.db"

# Check if files exist
if [ ! -f "$TRACE_FILE" ]; then
    echo "Error: Trace file not found at $TRACE_FILE"
    exit 1
fi

if [ ! -f "$DB_FILE" ]; then
    echo "Error: Database file not found at $DB_FILE"
    exit 1
fi

echo "Submitting analysis for Run ID: $RUN_ID"
echo "Trace: $TRACE_FILE"
echo "DB: $DB_FILE"

RESPONSE=$(curl -s -X POST http://localhost:8000/analyze \
  -F "trace_file=@${PWD}/${TRACE_FILE}" \
  -F "db_file=@${PWD}/${DB_FILE}" \
  -F "codebase_path=/app/jira_mcp_codebase")

echo "Response: $RESPONSE"

TASK_ID=$(echo $RESPONSE | jq -r '.task_id')

if [ "$TASK_ID" == "null" ] || [ -z "$TASK_ID" ]; then
    echo "Error: Failed to get task ID"
    exit 1
fi

echo "Task submitted! ID: $TASK_ID"
echo "Use 'curl http://localhost:8000/result/$TASK_ID' to check status."
echo "Or 'curl http://localhost:8000/download/$TASK_ID -o report_${RUN_ID}.md' to download when done."

