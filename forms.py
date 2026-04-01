import os
import re
import smtplib
import uuid
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import streamlit as st

from utils import calculate_next_due_date, extract_rent_info, safe_datetime, save_maintenance_photo

try:
    from icalendar import Alarm, Calendar, Event
    ICALENDAR_AVAILABLE = True
except ImportError:
    ICALENDAR_AVAILABLE = False


def send_email(to_email: str, subject: str, body_html: str, smtp_config: dict) -> bool:
    if not all([smtp_config["server"], smtp_config["port"], smtp_config["from"], smtp_config["password"]]):
        st.warning("⚠️ SMTP not configured. Check environment variables: SMTP_SERVER, SMTP_PORT, SMTP_FROM, SMTP_PASS")
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = smtp_config["from"]
        msg["To"] = to_email
        msg["Reply-To"] = smtp_config["from"]
        plain_text = re.sub(r"<[^>]+>", "", body_html or "")
        msg.attach(MIMEText(plain_text, "plain", "utf-8"))
        msg.attach(MIMEText(body_html or "", "html", "utf-8"))

        if smtp_config["use_ssl"]:
            with smtplib.SMTP_SSL(smtp_config["server"], smtp_config["port"], timeout=20) as server:
                server.login(smtp_config["from"], smtp_config["password"])
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_config["server"], smtp_config["port"], timeout=20) as server:
                server.ehlo()
                server.starttls()
                server.login(smtp_config["from"], smtp_config["password"])
                server.send_message(msg)
        return True
    except Exception as e:
        st.warning(f"⚠️ Failed to send email: {e}")
        return False


def generate_icalendar(reminder: dict) -> bytes | None:
    if not ICALENDAR_AVAILABLE:
        return None

    cal = Calendar()
    cal.add("prodid", "-//Tenancy Assistant//Rent Reminder//EN")
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("method", "PUBLISH")
    cal.add("x-wr-calname", f"Rent Reminders - {reminder['property_address'][:30]}")
    cal.add("x-wr-timezone", "UTC")

    now = datetime.now()
    duration_months = int(reminder.get("reminder_duration", 12))

    for days_before in sorted(reminder["reminder_days"]):
        try:
            due_day = int(reminder["due_date"])
            start_date = calculate_next_due_date(now, due_day)
            if days_before > 0:
                start_date = start_date - timedelta(days=days_before)
            if start_date < now:
                next_month = 1 if start_date.month == 12 else start_date.month + 1
                next_year = start_date.year + 1 if start_date.month == 12 else start_date.year
                start_date = safe_datetime(next_year, next_month, due_day)
                if days_before > 0:
                    start_date = start_date - timedelta(days=days_before)
        except Exception:
            continue

        end_year = start_date.year + (start_date.month + duration_months - 1) // 12
        end_month = (start_date.month + duration_months - 1) % 12 + 1
        _ = safe_datetime(end_year, end_month, start_date.day)

        event = Event()
        title = f"💰 Rent Due - ${reminder['rent_amount']}" if days_before == 0 else f"⏰ Rent Reminder ({days_before} days) - ${reminder['rent_amount']}"
        event.add("uid", f"{reminder['id']}-{days_before}days@tenancy-assistant")
        event.add("summary", title)
        event.add(
            "description",
            "\n".join(
                [
                    f"Property: {reminder['property_address']}",
                    f"Amount: ${reminder['rent_amount']}",
                    f"Due Date: Day {reminder['due_date']} of each month",
                    "",
                    f"Reminder created: {reminder['created_at']}",
                    f"Email: {reminder['email']}",
                ]
            ),
        )
        event.add("location", reminder["property_address"])
        event.add("dtstart", start_date.date())
        event.add("rrule", {"freq": "monthly", "count": duration_months})
        event.add("status", "CONFIRMED")
        event.add("categories", ["RENT", "PAYMENT", "REMINDER"])
        event.add("priority", 5 if days_before == 0 else 6)
        alarm = Alarm()
        alarm.add("action", "DISPLAY")
        alarm.add("description", title)
        alarm.add("trigger", timedelta(hours=-9))
        event.add_component(alarm)
        event.add("dtstamp", datetime.now())
        event.add("created", datetime.now())
        event.add("last-modified", datetime.now())
        cal.add_component(event)

    return cal.to_ical()


def show_maintenance_form(username: str, save_request, smtp_config: dict):
    st.markdown("---")
    st.markdown('<div class="form-container">', unsafe_allow_html=True)
    st.markdown("## 🔧 Submit Maintenance Request")

    with st.form(key="maintenance_form"):
        st.markdown("### Property Information")
        col1, col2 = st.columns(2)
        with col1:
            property_address = st.text_input("Property Address*", placeholder="123 Main St, Apt 4B")
            issue_type = st.selectbox("Issue Type*", ["Plumbing", "Electrical", "HVAC/Air Conditioning", "Appliances", "Structural", "Pest Control", "Other"])
            urgency = st.selectbox("Urgency Level*", ["Low", "Medium", "High", "Emergency"])
        with col2:
            email = st.text_input("Contact Email*", placeholder="your.email@example.com")
            preferred_date = st.date_input("Preferred Date*")
            preferred_time = st.selectbox("Preferred Time*", ["Morning (9am-12pm)", "Afternoon (12pm-3pm)", "Evening (3pm-6pm)", "Flexible"])

        description = st.text_area("Describe the issue*", placeholder="Please provide a detailed description of the maintenance issue...", height=150)
        uploaded_photos = st.file_uploader("Upload Photos (optional)", type=["jpg", "jpeg", "png", "gif"], accept_multiple_files=True, help="You can upload multiple photos of the issue")

        col_submit, col_cancel = st.columns(2)
        with col_submit:
            submit = st.form_submit_button("📤 Submit Request", use_container_width=True, type="primary")
        with col_cancel:
            cancel = st.form_submit_button("❌ Cancel", use_container_width=True)

        if submit:
            if property_address and issue_type and email and description:
                photo_paths = []
                if uploaded_photos:
                    for photo in uploaded_photos:
                        photo_paths.append(save_maintenance_photo(photo, username))

                request = {
                    "id": str(uuid.uuid4())[:8],
                    "property_address": property_address,
                    "type": issue_type,
                    "urgency": urgency,
                    "email": email,
                    "preferred_date": str(preferred_date),
                    "preferred_time": preferred_time,
                    "description": description,
                    "photos": photo_paths,
                    "status": "Pending",
                    "submitted_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }

                st.session_state.maintenance_requests.append(request)
                save_request(username, request)
                send_email(email, "Maintenance Request Received", f"<p>Request {request['id']} submitted.</p>", smtp_config)
                st.success(f"✅ Maintenance request submitted! Request ID: {request['id']}")
                st.session_state.show_maintenance_form = False
                st.balloons()
                st.rerun()
            else:
                st.error("⚠️ Please fill in all required fields marked with *")

        if cancel:
            st.session_state.show_maintenance_form = False
            st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)


def show_rent_reminder_form(username: str, vectorstore, save_reminder, smtp_config: dict):
    st.markdown("---")
    st.markdown('<div class="form-container">', unsafe_allow_html=True)
    st.markdown("## 💰 Set Up Rent Payment Reminder")

    auto_detected = {}
    if st.session_state.chat_history:
        for msg in reversed(st.session_state.chat_history):
            if msg["role"] == "user":
                auto_detected = extract_rent_info(msg["content"])
                break

    contract_info = {}
    if vectorstore is not None:
        try:
            docs = vectorstore.similarity_search("rent payment amount due date", k=3)
            if docs:
                contract_info = extract_rent_info(" ".join([d.page_content for d in docs]))
        except Exception:
            pass

    default_amount = auto_detected.get("rent_amount") or contract_info.get("rent_amount") or 0.0
    default_due = auto_detected.get("due_date") or contract_info.get("due_date") or 1

    with st.form(key="rent_reminder_form"):
        col1, col2 = st.columns(2)
        with col1:
            property_address = st.text_input("Property Address*", placeholder="123 Main St, Apt 4B")
            rent_amount = st.number_input("Monthly Rent Amount ($)*", min_value=0.0, value=float(default_amount), step=50.0)
            due_date = st.number_input("Rent Due Date (Day of Month)*", min_value=1, max_value=31, value=int(default_due))
        with col2:
            reminder_email = st.text_input("Reminder Email*", placeholder="your.email@example.com")
            reminder_days = st.multiselect("Remind Me (Days Before Due Date)*", [1, 2, 3, 5, 7, 10, 14], default=[7, 3, 1])
            reminder_duration = st.number_input("Reminder Duration (Months)*", min_value=1, max_value=60, value=12)

        landlord_info = st.text_area("Landlord/Payment Details", height=100)
        notes = st.text_area("Notes", height=80)

        col_submit, col_cancel = st.columns(2)
        with col_submit:
            submit = st.form_submit_button("💾 Create Reminder", use_container_width=True, type="primary")
        with col_cancel:
            cancel = st.form_submit_button("❌ Cancel", use_container_width=True)

        if submit:
            if property_address and rent_amount > 0 and reminder_email and reminder_days and reminder_duration > 0:
                today = datetime.now()
                _ = safe_datetime(today.year, today.month, int(due_date))
                next_due = calculate_next_due_date(today, int(due_date))
                next_reminder_date = next_due - timedelta(days=max(reminder_days))
                reminder = {
                    "id": str(uuid.uuid4())[:8],
                    "property_address": property_address,
                    "rent_amount": rent_amount,
                    "due_date": due_date,
                    "email": reminder_email,
                    "reminder_days": sorted(reminder_days, reverse=True),
                    "reminder_duration": reminder_duration,
                    "landlord_info": landlord_info,
                    "notes": notes,
                    "next_reminder": str(next_reminder_date),
                    "status": "Active",
                    "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                st.session_state.rent_reminders.append(reminder)
                save_reminder(username, reminder)
                send_email(reminder_email, "Rent Reminder Created", f"<p>Reminder {reminder['id']} created.</p>", smtp_config)
                st.success(f"✅ Rent reminder created! Next reminder: {next_reminder_date}")
                st.session_state.show_reminder_form = False
                st.balloons()
                st.rerun()
            else:
                st.error("⚠️ Please fill in all required fields marked with *")

        if cancel:
            st.session_state.show_reminder_form = False
            st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)
