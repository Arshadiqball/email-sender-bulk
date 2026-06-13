#!/usr/bin/env python3
"""
Free SMTP Email Sender System - Web Version
A comprehensive tool to send emails using free SMTP providers
"""

from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash, Response
import smtplib
import socket
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import base64
try:
    import dns.resolver
    DNS_AVAILABLE = True
except ImportError:
    DNS_AVAILABLE = False
    print("Warning: dnspython not installed. Email bounce checking will be limited.")
import json
import os
import csv
import io
import uuid
import shutil
import sqlite3
import requests
import re
import traceback
from datetime import datetime
from pathlib import Path
from contextlib import closing
from openai import OpenAI

app = Flask(__name__)
app.secret_key = os.urandom(24)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size

# Create uploads directory if it doesn't exist
UPLOAD_DIR = Path('uploads')
UPLOAD_DIR.mkdir(exist_ok=True)

# Database file
DB_FILE = 'contacts.db'

# Settings file for email signature
SETTINGS_FILE = 'email_settings.json'
SMTP_CONFIGS_FILE = 'smtp_configs.json'

# OpenAI API Key
OPENAI_API_KEY = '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'

# Initialize OpenAI client lazily to avoid import errors
def get_openai_client():
    """Get OpenAI client instance"""
    try:
        import os
        import httpx
        
        # Clear any proxy-related environment variables that might interfere
        proxy_vars = ['HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy']
        original_proxies = {}
        for var in proxy_vars:
            if var in os.environ:
                original_proxies[var] = os.environ[var]
                del os.environ[var]
        
        try:
            # Set API key in environment
            os.environ['OPENAI_API_KEY'] = OPENAI_API_KEY
            
            # Create a custom httpx client without proxies to avoid the error
            # This works around the httpx version incompatibility
            custom_http_client = httpx.Client(
                timeout=httpx.Timeout(30.0),
                follow_redirects=True
            )
            
            # Create OpenAI client with custom http_client
            client = OpenAI(http_client=custom_http_client)
            return client
        finally:
            # Restore original proxy settings if they existed
            for var, value in original_proxies.items():
                os.environ[var] = value
                
    except Exception as e:
        print(f"Warning: Could not initialize OpenAI client: {e}")
        traceback.print_exc()
        # Fallback: try with just environment variable
        try:
            import os
            os.environ['OPENAI_API_KEY'] = OPENAI_API_KEY
            return OpenAI()
        except Exception as e2:
            print(f"Fallback also failed: {e2}")
            return None

def init_db():
    """Initialize the database with contacts table"""
    with closing(sqlite3.connect(DB_FILE)) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                title TEXT,
                company_name TEXT,
                industries TEXT,
                keywords TEXT,
                account_name TEXT,
                website_url TEXT,
                logo_url TEXT,
                email TEXT UNIQUE,
                phone TEXT,
                sanitized_phone TEXT,
                address TEXT,
                subject TEXT,
                message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Create index on email for faster lookups
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_email ON contacts(email)
        ''')
        
        # Add sent column if it doesn't exist (migration)
        try:
            cursor.execute('ALTER TABLE contacts ADD COLUMN sent INTEGER DEFAULT 0')
            conn.commit()
        except sqlite3.OperationalError:
            # Column already exists, ignore
            pass
        
        # Add bounced column if it doesn't exist (migration)
        try:
            cursor.execute('ALTER TABLE contacts ADD COLUMN bounced TEXT DEFAULT NULL')
            conn.commit()
        except sqlite3.OperationalError:
            # Column already exists, ignore
            pass
        
        # Add subject and message columns if they don't exist (for existing databases)
        try:
            cursor.execute('ALTER TABLE contacts ADD COLUMN subject TEXT')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        try:
            cursor.execute('ALTER TABLE contacts ADD COLUMN message TEXT')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sent_emails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contact_id INTEGER,
                to_email TEXT NOT NULL,
                from_email TEXT,
                subject TEXT,
                body TEXT,
                tracking_token TEXT UNIQUE NOT NULL,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                opened INTEGER DEFAULT 0,
                opened_at TIMESTAMP,
                open_count INTEGER DEFAULT 0,
                FOREIGN KEY (contact_id) REFERENCES contacts(id)
            )
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_tracking_token ON sent_emails(tracking_token)
        ''')
        
        try:
            cursor.execute('ALTER TABLE sent_emails ADD COLUMN body TEXT')
        except sqlite3.OperationalError:
            pass
        
        conn.commit()

def get_db():
    """Get database connection"""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

# Initialize database on startup
init_db()

# Load SMTP providers
def load_providers():
    """Load SMTP providers from JSON file"""
    try:
        with open('smtp_providers.json', 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        return []

PROVIDERS = load_providers()

def load_saved_smtp_configs():
    """Load persisted SMTP configurations from disk."""
    try:
        if os.path.exists(SMTP_CONFIGS_FILE):
            with open(SMTP_CONFIGS_FILE, 'r') as f:
                configs = json.load(f)
                if isinstance(configs, list):
                    return configs
    except Exception as e:
        print(f"Error loading SMTP configs: {e}")
    return []

def save_smtp_configs(configs):
    """Persist SMTP configurations to disk."""
    try:
        with open(SMTP_CONFIGS_FILE, 'w') as f:
            json.dump(configs, f, indent=2)
        return True
    except Exception as e:
        print(f"Error saving SMTP configs: {e}")
        return False

def ensure_smtp_configs_in_session():
    """Ensure SMTP configs are available in session (load from disk if needed)."""
    if 'smtp_configs' not in session or not session.get('smtp_configs'):
        saved_configs = load_saved_smtp_configs()
        if saved_configs:
            session['smtp_configs'] = saved_configs
            session.modified = True

@app.route('/')
def index():
    """Main page with provider list"""
    return render_template('index.html', providers=PROVIDERS)

@app.route('/configure')
def configure():
    """SMTP configuration page"""
    provider_name = request.args.get('provider', '')
    provider = next((p for p in PROVIDERS if p['name'] == provider_name), None)
    return render_template('configure.html', provider=provider, providers=PROVIDERS)

@app.route('/settings')
def settings_page():
    """Email signature settings page"""
    settings = load_email_settings()
    return render_template('settings.html', settings=settings)

@app.route('/api/get_email_settings', methods=['GET'])
def get_email_settings():
    """Get current email signature settings"""
    settings = load_email_settings()
    return jsonify(settings)

@app.route('/api/save_email_settings', methods=['POST'])
def save_email_settings_api():
    """Save email signature settings"""
    try:
        data = request.json
        signature = data.get('signature', '').strip()
        
        if not signature:
            return jsonify({'success': False, 'message': 'Signature cannot be empty'}), 400
        
        settings = {
            "signature": signature
        }
        
        if save_email_settings(settings):
            return jsonify({'success': True, 'message': 'Settings saved successfully'})
        else:
            return jsonify({'success': False, 'message': 'Failed to save settings'}), 500
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500

@app.route('/send')
def send_page():
    """Email sending page"""
    ensure_smtp_configs_in_session()
    # Get email, subject, message, and contact_id from query params if provided
    email = request.args.get('email', '')
    subject = request.args.get('subject', '')
    message = request.args.get('message', '')
    contact_id = request.args.get('contact_id', '')
    
    # Check if any SMTP configs exist
    if 'smtp_configs' not in session or not session.get('smtp_configs'):
        flash('Please configure SMTP settings first', 'warning')
        # Still show the page but with warning
        return render_template('send.html', prefill_email=email, prefill_subject=subject, prefill_message=message, contact_id=contact_id)
    
    return render_template('send.html', prefill_email=email, prefill_subject=subject, prefill_message=message, contact_id=contact_id)

@app.route('/api/test_connection', methods=['POST'])
def test_connection():
    """Test SMTP connection"""
    try:
        data = request.json
        server = data.get('server')
        port = int(data.get('port', 587))
        email = data.get('email')
        password = data.get('password')
        security = data.get('security', 'TLS')
        
        if not all([server, port, email, password]):
            return jsonify({'success': False, 'message': 'Please fill in all fields'})
        
        # Test connection
        if security == 'TLS':
            smtp = smtplib.SMTP(server, port, timeout=10)
            smtp.starttls()
        elif security == 'SSL':
            smtp = smtplib.SMTP_SSL(server, port, timeout=10)
        else:
            smtp = smtplib.SMTP(server, port, timeout=10)
        
        smtp.login(email, password)
        smtp.quit()
        
        # Save configuration to session (support multiple configs)
        if 'smtp_configs' not in session:
            session['smtp_configs'] = []
        
        # Get provider name from form or use default
        provider_name = data.get('provider_name', '')
        if not provider_name:
            # Try to match with known providers
            matching_provider = next((p for p in PROVIDERS if p['smtp_server'] == server), None)
            if matching_provider:
                provider_name = matching_provider['name']
            else:
                provider_name = f"{email} ({server})"
        
        config = {
            'server': server,
            'port': port,
            'email': email,
            'password': password,
            'security': security,
            'name': provider_name,
            'created_at': datetime.now().isoformat()
        }
        
        # Check if config already exists (same email and server)
        existing = next((c for c in session['smtp_configs'] 
                       if c['email'] == email and c['server'] == server), None)
        if existing:
            # Update existing
            existing.update(config)
        else:
            # Add new
            session['smtp_configs'].append(config)
        
        session.modified = True
        save_smtp_configs(session.get('smtp_configs', []))
        
        return jsonify({'success': True, 'message': 'Connection successful!'})
        
    except smtplib.SMTPAuthenticationError:
        return jsonify({'success': False, 'message': 'Authentication failed. Check your email and password.'})
    except smtplib.SMTPConnectError:
        return jsonify({'success': False, 'message': 'Could not connect to SMTP server. Check server and port.'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'Connection failed: {str(e)}'})

@app.route('/api/send_email', methods=['POST'])
def send_email():
    """Send email"""
    try:
        ensure_smtp_configs_in_session()
        if 'smtp_configs' not in session or not session['smtp_configs']:
            return jsonify({'success': False, 'message': 'Please configure SMTP settings first'})
        
        data = request.json
        to_email = data.get('to')
        subject = data.get('subject')
        body = data.get('body')
        config_id = data.get('config_id')  # Optional: specify which config to use
        
        if not all([to_email, subject, body]):
            return jsonify({'success': False, 'message': 'Please fill in all fields'})
        
        # Get config to use
        if config_id:
            config = next((c for c in session['smtp_configs'] 
                          if c.get('id') == config_id or c.get('name') == config_id), None)
            if not config:
                return jsonify({'success': False, 'message': 'Selected SMTP configuration not found'})
        else:
            # Use first available config
            config = session['smtp_configs'][0]
        
        # Always append signature to body if not already present (case-insensitive)
        signature = get_email_signature()
        body_lower = body.lower()
        if "best regards" not in body_lower and "faisal" not in body_lower:
            body = body.rstrip() + signature
        
        # Generate tracking token
        tracking_token = str(uuid.uuid4())
        
        # Build tracking pixel URL using the request host
        base_url = request.url_root.rstrip('/')
        tracking_pixel_url = f"{base_url}/track/{tracking_token}.png"
        
        # Convert plain text body to HTML with tracking pixel
        html_body = body.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        html_body = html_body.replace('\n', '<br>')
        html_body = f"""<html><body>
<div style="font-family: Arial, sans-serif; font-size: 14px; color: #333;">
{html_body}
</div>
<img src="{tracking_pixel_url}" width="1" height="1" style="display:none;" alt="">
</body></html>"""
        
        # Create message with both plain text and HTML
        msg = MIMEMultipart('alternative')
        msg['From'] = config['email']
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))
        msg.attach(MIMEText(html_body, 'html'))
        
        # Connect and send
        server = config['server']
        port = config['port']
        security = config['security']
        
        if security == 'TLS':
            smtp = smtplib.SMTP(server, port, timeout=10)
            smtp.starttls()
        elif security == 'SSL':
            smtp = smtplib.SMTP_SSL(server, port, timeout=10)
        else:
            smtp = smtplib.SMTP(server, port, timeout=10)
        
        smtp.login(config['email'], config['password'])
        smtp.send_message(msg)
        smtp.quit()
        
        # Log sent email with tracking token
        contact_id = data.get('contact_id')
        try:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO sent_emails (contact_id, to_email, from_email, subject, body, tracking_token)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (contact_id, to_email, config['email'], subject, body, tracking_token))
            
            if contact_id:
                cursor.execute('''
                    UPDATE contacts 
                    SET sent = 1, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (contact_id,))
                print(f"Marked contact {contact_id} as sent")
            
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Error logging sent email: {str(e)}")
        
        return jsonify({'success': True, 'message': 'Email sent successfully!'})
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Failed to send email: {str(e)}'})

@app.route('/api/providers')
def get_providers():
    """Get all providers"""
    return jsonify(PROVIDERS)

def check_email_bounce(email):
    """
    Check if an email address is likely to bounce by verifying:
    1. Email format
    2. Domain exists and has MX records
    3. SMTP server accepts the email address (RCPT TO)
    """
    try:
        # Step 1: Basic email format validation
        if '@' not in email or '.' not in email.split('@')[1]:
            return {'bounced': True, 'reason': 'Invalid email format'}
        
        # Step 2: Extract domain
        domain = email.split('@')[1]
        
        # Step 3: Check if domain has MX records (if DNS library available)
        if DNS_AVAILABLE:
            try:
                mx_records = dns.resolver.resolve(domain, 'MX')
                if not mx_records:
                    return {'bounced': True, 'reason': 'No MX records found'}
                mx_host = str(mx_records[0].exchange).rstrip('.')
            except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.Timeout):
                return {'bounced': True, 'reason': 'Domain not found or no MX records'}
            except Exception as e:
                print(f"DNS lookup error for {domain}: {str(e)}")
                # Try to get MX via socket as fallback
                try:
                    mx_host = domain
                except:
                    return {'bounced': True, 'reason': 'Could not resolve domain'}
        else:
            # Fallback: try to connect directly to domain on port 25
            mx_host = domain
        
        # Step 4: Try SMTP RCPT TO check
        try:
            # Connect to SMTP server
            smtp = smtplib.SMTP(timeout=10)
            smtp.set_debuglevel(0)
            smtp.connect(mx_host, 25)
            
            # HELO command
            smtp.helo(socket.getfqdn())
            
            # MAIL FROM (use a dummy sender)
            smtp.mail('info@gmail.com')
            
            # RCPT TO - this is where we check if email is valid
            code, message = smtp.rcpt(email)
            smtp.quit()
            
            # Check response code
            # 250 = success (email accepted)
            # 550 = mailbox unavailable (bounce)
            # 551 = user not local (bounce)
            # 553 = mailbox name not allowed (bounce)
            if code == 250:
                return {'bounced': False, 'reason': 'Valid email'}
            else:
                msg = message.decode() if isinstance(message, bytes) else str(message)
                return {'bounced': True, 'reason': f'SMTP rejected: {code} {msg[:100]}'}
                
        except smtplib.SMTPRecipientsRefused:
            return {'bounced': True, 'reason': 'Recipient refused by server'}
        except smtplib.SMTPServerDisconnected:
            return {'bounced': True, 'reason': 'Server disconnected'}
        except socket.timeout:
            return {'bounced': True, 'reason': 'Connection timeout'}
        except socket.gaierror:
            return {'bounced': True, 'reason': 'Could not resolve MX host'}
        except Exception as e:
            print(f"SMTP check error for {email}: {str(e)}")
            # If we can't verify, assume it might be valid (don't mark as bounced)
            return {'bounced': False, 'reason': 'Could not verify (assumed valid)'}
            
    except Exception as e:
        print(f"Error checking bounce for {email}: {str(e)}")
        traceback.print_exc()
        return {'bounced': False, 'reason': f'Error: {str(e)}'}

@app.route('/api/check_bounce', methods=['POST'])
def check_bounce():
    """Check if a single email bounces"""
    try:
        data = request.get_json()
        contact_id = data.get('contact_id')
        email = data.get('email')
        
        if not contact_id and not email:
            return jsonify({'success': False, 'message': 'Contact ID or email is required'}), 400
        
        # If contact_id provided, get email from database
        if contact_id:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('SELECT email FROM contacts WHERE id = ?', (contact_id,))
            result = cursor.fetchone()
            if not result:
                conn.close()
                return jsonify({'success': False, 'message': 'Contact not found'}), 404
            email = dict(result)['email']
            conn.close()
        
        if not email:
            return jsonify({'success': False, 'message': 'Email address is required'}), 400
        
        # Check bounce
        result = check_email_bounce(email)
        
        # Update database if contact_id provided
        if contact_id:
            conn = get_db()
            cursor = conn.cursor()
            if result['bounced']:
                cursor.execute('''
                    UPDATE contacts 
                    SET bounced = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (result['reason'], contact_id))
            else:
                cursor.execute('''
                    UPDATE contacts 
                    SET bounced = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', ('-', contact_id))
            conn.commit()
            conn.close()
        
        return jsonify({
            'success': True,
            'bounced': result['bounced'],
            'reason': result['reason'],
            'email': email
        })
        
    except Exception as e:
        print(f"Error in check_bounce: {str(e)}")
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': f'Error: {str(e)}'
        }), 500


@app.route('/api/configured_providers')
def get_configured_providers():
    """Get all configured SMTP providers"""
    ensure_smtp_configs_in_session()
    if 'smtp_configs' not in session:
        return jsonify([])
    
    # Return configs without passwords for security
    configs = []
    for config in session['smtp_configs']:
        configs.append({
            'id': config.get('name', config['email']),
            'name': config.get('name', f"{config['email']} ({config['server']})"),
            'email': config['email'],
            'server': config['server'],
            'port': config['port'],
            'security': config['security']
        })
    
    return jsonify(configs)

def cleanup_old_csv_files():
    """Remove CSV files older than 24 hours"""
    try:
        current_time = datetime.now()
        for csv_file in UPLOAD_DIR.glob('*.csv'):
            file_time = datetime.fromtimestamp(csv_file.stat().st_mtime)
            if (current_time - file_time).total_seconds() > 86400:  # 24 hours
                csv_file.unlink()
    except Exception:
        pass  # Ignore cleanup errors

def normalize_email(email):
    """Normalize email address for comparison"""
    if not email:
        return None
    return email.strip().lower()

def insert_contacts_to_db(rows):
    """Insert contacts into database with deduplication"""
    conn = get_db()
    cursor = conn.cursor()
    
    inserted_count = 0
    duplicate_count = 0
    skipped_count = 0
    
    for row in rows:
        # Normalize email for comparison
        email = normalize_email(row.get('Email') or row.get('email', ''))
        
        if not email:
            skipped_count += 1
            continue
        
        # Map CSV columns to database columns (case-insensitive)
        contact_data = {
            'name': row.get('Name') or row.get('name', ''),
            'title': row.get('Title') or row.get('title', ''),
            'company_name': row.get('Company_Name') or row.get('company_name', ''),
            'industries': row.get('Industries') or row.get('industries', ''),
            'keywords': row.get('Keywords') or row.get('keywords', ''),
            'account_name': row.get('Account_Name') or row.get('account_name', ''),
            'website_url': row.get('Website_URL') or row.get('website_url', ''),
            'logo_url': row.get('Logo_URL') or row.get('logo_url', ''),
            'email': email,
            'phone': row.get('Phone') or row.get('phone', ''),
            'sanitized_phone': row.get('Sanitized_Phone') or row.get('sanitized_phone', ''),
            'address': row.get('Address') or row.get('address', '')
        }
        
        try:
            # Check if email already exists
            cursor.execute('SELECT id FROM contacts WHERE email = ?', (email,))
            existing = cursor.fetchone()
            
            if existing:
                # Update existing record
                cursor.execute('''
                    UPDATE contacts 
                    SET name = ?, title = ?, company_name = ?, industries = ?, 
                        keywords = ?, account_name = ?, website_url = ?, logo_url = ?,
                        phone = ?, sanitized_phone = ?, address = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE email = ?
                ''', (
                    contact_data['name'], contact_data['title'], contact_data['company_name'],
                    contact_data['industries'], contact_data['keywords'], contact_data['account_name'],
                    contact_data['website_url'], contact_data['logo_url'], contact_data['phone'],
                    contact_data['sanitized_phone'], contact_data['address'], email
                ))
                duplicate_count += 1
            else:
                # Insert new record
                cursor.execute('''
                    INSERT INTO contacts 
                    (name, title, company_name, industries, keywords, account_name, 
                     website_url, logo_url, email, phone, sanitized_phone, address)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    contact_data['name'], contact_data['title'], contact_data['company_name'],
                    contact_data['industries'], contact_data['keywords'], contact_data['account_name'],
                    contact_data['website_url'], contact_data['logo_url'], email,
                    contact_data['phone'], contact_data['sanitized_phone'], contact_data['address']
                ))
                inserted_count += 1
            
            conn.commit()
        except sqlite3.IntegrityError:
            # Email already exists (shouldn't happen due to check, but handle anyway)
            duplicate_count += 1
            conn.rollback()
        except Exception as e:
            conn.rollback()
            raise e
    
    conn.close()
    return inserted_count, duplicate_count, skipped_count

@app.route('/upload', methods=['GET', 'POST'])
def upload_csv():
    """CSV upload and display page"""
    if request.method == 'POST':
        if 'csv_file' not in request.files:
            flash('No file selected', 'error')
            return redirect(request.url)
        
        file = request.files['csv_file']
        if file.filename == '':
            flash('No file selected', 'error')
            return redirect(request.url)
        
        if not file.filename.endswith('.csv'):
            flash('Please upload a CSV file', 'error')
            return redirect(request.url)
        
        try:
            # Read CSV file
            stream = io.StringIO(file.stream.read().decode("UTF8"), newline=None)
            csv_reader = csv.DictReader(stream)
            rows = list(csv_reader)
            
            if not rows:
                flash('CSV file is empty', 'error')
                return redirect(request.url)
            
            # Insert into database with deduplication
            inserted, duplicates, skipped = insert_contacts_to_db(rows)
            
            # Create success message
            messages = []
            if inserted > 0:
                messages.append(f'{inserted} new contacts inserted')
            if duplicates > 0:
                messages.append(f'{duplicates} duplicates skipped/updated')
            if skipped > 0:
                messages.append(f'{skipped} rows skipped (no email)')
            
            flash(' | '.join(messages), 'success')
            return redirect(url_for('list_contacts'))
            
        except Exception as e:
            flash(f'Error processing CSV file: {str(e)}', 'error')
            return redirect(request.url)
    
    return render_template('upload.html')

def fetch_website_content(url):
    """Fetch website content for analysis"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        return response.text[:5000]  # Limit to first 5000 chars
    except Exception as e:
        return None

def load_email_settings():
    """Load email signature settings from file"""
    default_signature = "Best Regards,\nFaisal"
    
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, 'r') as f:
                settings = json.load(f)
                # Support both old format (multiple fields) and new format (single signature)
                if "signature" in settings:
                    return {"signature": settings["signature"]}
                elif "sender_name" in settings:
                    # Convert old format to new format
                    closing = settings.get("closing", "Best regards")
                    sender_name = settings.get("sender_name", "Faisal")
                    return {"signature": f"{closing},\n{sender_name}"}
    except Exception as e:
        print(f"Error loading email settings: {e}")
    
    return {"signature": default_signature}

def save_email_settings(settings):
    """Save email signature settings to file"""
    try:
        with open(SETTINGS_FILE, 'w') as f:
            json.dump(settings, f, indent=2)
        return True
    except Exception as e:
        print(f"Error saving email settings: {e}")
        return False

def get_email_signature():
    """Get the email signature that will be appended to all emails"""
    settings = load_email_settings()
    signature = settings.get("signature", "Best Regards,\nFaisal")
    # Ensure signature starts with newlines for proper formatting
    if not signature.startswith('\n'):
        return f"\n\n{signature}"
    elif signature.startswith('\n') and not signature.startswith('\n\n'):
        return f"\n{signature}"
    return signature

def enforce_greeting_line_break(message, recipient_name):
    """Ensure there is a blank line after 'Hi <name>,' greeting."""
    if not message:
        return message

    name = (recipient_name or "").strip()
    first_name = name.split()[0] if name else ""
    greeting_candidates = []
    if name:
        greeting_candidates.extend([f"Hi {name},", f"Hi {name}", f"Hello {name},", f"Hello {name}"])
    if first_name and first_name.lower() != name.lower():
        greeting_candidates.extend([f"Hi {first_name},", f"Hi {first_name}", f"Hello {first_name},", f"Hello {first_name}"])
    greeting_candidates.extend(["Hi there,", "Hi there", "Hello there,", "Hello there"])

    normalized = message.replace("\r\n", "\n").lstrip()
    for greeting in greeting_candidates:
        if normalized.startswith(f"{greeting} "):
            remainder = normalized[len(greeting):].lstrip()
            return f"{greeting}\n\n{remainder}"

        escaped_greeting = re.escape(greeting)
        pattern = rf"^\s*{escaped_greeting}\n(?!\n)"
        if re.match(pattern, normalized):
            return re.sub(pattern, f"{greeting}\n\n", normalized, count=1)

    generic_pattern = r"^\s*((?:Hi|Hello)\s+[A-Za-z][A-Za-z'\-]*,)\s+(?!\n)"
    generic_match = re.match(generic_pattern, normalized)
    if generic_match:
        greeting = generic_match.group(1).strip()
        remainder = normalized[generic_match.end():].lstrip()
        return f"{greeting}\n\n{remainder}"

    return normalized

def analyze_website_with_ai(website_url, company_name, name, title, industries, keywords, address=None):
    """Use OpenAI to generate B2B cold email subject and message"""
    try:
        # Build context for AI using the new B2B cold email prompt
        context = f"""You are an expert B2B cold email copywriter.

Your task is to write a short, personalized cold email for a US-based business owner.

Service we are offering:
AI-driven automation, CRM integration, workflow automation using n8n, OpenAI, and custom AI agents.

Lead Data:
Company Name: {company_name or 'Unknown'}
Industry: {industries or 'Unknown'}
Job Title: {title or 'Unknown'}
Location: {address or 'Unknown'}
Website: {website_url or 'Not provided'}

Instructions:
- Keep email under 120 words (NOT including signature - signature will be added separately)
- Make it human, not salesy
- Mention 1 possible pain point relevant to their industry
- Show how AI + automation can save time or increase revenue
- Add soft CTA (not pushy)
- Avoid spammy words like: boost, guarantee, best, free trial
- No emojis
- Make subject line short and curiosity-driven
- Address them by name if available: {name or 'there'}

CRITICAL RULES - YOU MUST FOLLOW THESE EXACTLY:
- The message MUST end with your question or CTA (e.g., "Would you be open to...?" or "Let me know if...")
- DO NOT write "Best regards" - this is FORBIDDEN
- DO NOT write "Regards" - this is FORBIDDEN  
- DO NOT write "Sincerely" - this is FORBIDDEN
- DO NOT write any closing phrase - this is FORBIDDEN
- DO NOT write sender name (like "Faisal") - this is FORBIDDEN
- DO NOT write position (like "Project Manager") - this is FORBIDDEN
- DO NOT write phone numbers - this is FORBIDDEN
- DO NOT write websites or URLs - this is FORBIDDEN
- DO NOT write email addresses - this is FORBIDDEN
- The message must end with ONLY your question/CTA, nothing else
- If you include ANY closing, signature, or sender info, your response is WRONG

CRITICAL: You must respond with ONLY a valid JSON object in this exact format. Do not include any markdown, code blocks, or explanatory text. Only return the JSON:
{{"subject": "Your subject line here", "message": "Your complete message here"}}
IMPORTANT: Try not to be very specific becuase we don't know the actual need so just be little general.
IMPORTANT: The message should end with ONLY your question or CTA. ABSOLUTELY NO "Best regards", NO "Regards", NO "Sincerely", NO signature, NO sender name, NO contact info, NO website, NO email - NOTHING after your question/CTA. The system adds the signature automatically."""
        
        # Get OpenAI client
        client = get_openai_client()
        if not client:
            print(f"ERROR: OpenAI client not available for {company_name}")
            return None, None
        
        print(f"OpenAI client initialized successfully for {company_name}")
        
        # Call OpenAI with JSON response format
        try:
            print(f"Calling OpenAI API for {company_name}...")
            print(f"Context length: {len(context)} characters")
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are an expert B2B cold email copywriter. Write short, personalized cold emails that are human and not salesy. Avoid spammy words like boost, guarantee, best, free trial. Keep emails under 120 words. CRITICAL RULE: Your message MUST end with ONLY your question or CTA. You are FORBIDDEN from writing 'Best regards', 'Regards', 'Sincerely', sender names, phone numbers, websites, or emails. If you include ANY of these, your response is WRONG. The system automatically adds the signature - you must NOT include it. You MUST respond with valid JSON only in this format: {\"subject\": \"...\", \"message\": \"...\"}"},
                    {"role": "user", "content": context}
                ],
                temperature=0.8,
                max_tokens=500,
                response_format={"type": "json_object"}
            )
            print(f"OpenAI API call successful for {company_name}")
            print(f"Response object type: {type(response)}")
            print(f"Has choices: {hasattr(response, 'choices')}")
        except Exception as e:
            print(f"OpenAI API error for {company_name}: {str(e)}")
            print(f"Error type: {type(e).__name__}")
            traceback.print_exc()
            return None, None
        
        # Parse response
        if not response:
            print(f"ERROR: No response object returned for {company_name}")
            return None, None
            
        if not hasattr(response, 'choices'):
            print(f"ERROR: Response has no 'choices' attribute for {company_name}")
            print(f"Response attributes: {dir(response)}")
            return None, None
            
        if not response.choices or len(response.choices) == 0:
            print(f"ERROR: Empty choices in response for {company_name}")
            return None, None
        
        if not hasattr(response.choices[0], 'message'):
            print(f"ERROR: No message in first choice for {company_name}")
            return None, None
            
        if not hasattr(response.choices[0].message, 'content'):
            print(f"ERROR: No content in message for {company_name}")
            return None, None
        
        content = response.choices[0].message.content
        if not content:
            print(f"ERROR: Empty content in response for {company_name}")
            return None, None
            
        content = content.strip()
        print(f"OpenAI raw response for {company_name} (length: {len(content)}): {content[:500]}...")  # Debug log
        
        # Try to parse JSON
        try:
            # Remove markdown code blocks if present
            original_content = content
            if '```json' in content:
                content = content.split('```json')[1].split('```')[0].strip()
            elif '```' in content:
                content = content.split('```')[1].split('```')[0].strip()
            
            # Try to find JSON object in the content
            json_start = content.find('{')
            json_end = content.rfind('}') + 1
            if json_start >= 0 and json_end > json_start:
                content = content[json_start:json_end]
            
            result = json.loads(content)
            subject = result.get('subject', '').strip()
            message = result.get('message', '').strip()
            
            # Post-process and clean up subject words that sound spammy.
            spam_words = ['Enhance ', 'Transform ', 'Revolutionize ', 'Unlock ', 'Elevate ', 'Optimize ', 'Maximize ',
                         'Boost ', 'Guarantee ', 'Best ', 'Free Trial ',
                         'Enhance', 'Transform', 'Revolutionize', 'Unlock', 'Elevate', 'Optimize', 'Maximize',
                         'Boost', 'Guarantee', 'Best', 'Free Trial']
            for word in spam_words:
                if subject.startswith(word):
                    subject = subject[len(word):].strip()
                    # Capitalize first letter
                    if subject:
                        subject = subject[0].upper() + subject[1:] if len(subject) > 1 else subject.upper()
                    break
            
            # Also check if subject contains these words and remove them
            for word in ['Enhance', 'Transform', 'Revolutionize', 'Boost', 'Guarantee']:
                if word in subject and subject.startswith(word + ' '):
                    subject = subject.replace(word + ' ', '', 1).strip()
                    if subject:
                        subject = subject[0].upper() + subject[1:] if len(subject) > 1 else subject.upper()
            
            # AGGRESSIVELY remove any signature that AI might have added (we'll add it separately when sending)
            # This is critical - signatures should NEVER be stored in the database
            
            # Get signature components to detect from settings
            settings = load_email_settings()
            signature_text = settings.get("signature", "")
            
            # Extract signature lines for detection
            signature_lines = [line.strip().lower() for line in signature_text.split('\n') if line.strip()]
            
            # Step 0: CRITICAL - If the configured signature appears in the message, remove it completely
            if signature_text:
                # Check each line of the signature
                for sig_line in signature_lines:
                    if sig_line:
                        # Remove the signature line and everything after it if found
                        sig_index = message.lower().find(sig_line)
                        if sig_index > 0:
                            # If found after 60% of message, it's likely a signature
                            if sig_index > len(message) * 0.6:
                                message = message[:sig_index].strip()
                                break
                        # Also check if it's at the start of a line (more likely to be signature)
                        lines = message.split('\n')
                        for i, line in enumerate(lines):
                            if sig_line in line.lower() and i > len(lines) * 0.6:
                                # Remove from this line onwards
                                message = '\n'.join(lines[:i]).strip()
                                break
            
            # Step 1: Remove common closings and everything after them (case-insensitive)
            # This is CRITICAL - remove ALL closings aggressively
            closings = ["best regards", "regards", "sincerely", "thank you", "thanks", "warm regards", 
                       "kind regards", "yours sincerely", "yours truly", "best", "cheers", "yours",
                       "best wishes", "take care", "looking forward"]
            message_lower = message.lower()
            
            # Find the earliest closing and remove everything from there
            earliest_closing_index = len(message)
            for closing in closings:
                if closing in message_lower:
                    closing_index = message_lower.find(closing)
                    if closing_index > 0 and closing_index < earliest_closing_index:
                        earliest_closing_index = closing_index
            
            if earliest_closing_index < len(message):
                message = message[:earliest_closing_index].strip()
                message_lower = message.lower()
            
            # Also check for standalone "Best," or "Regards," at the end
            message_lines = message.split('\n')
            if len(message_lines) > 1:
                last_line = message_lines[-1].strip().lower()
                if last_line in ["best,", "regards,", "sincerely,", "thanks,", "thank you,"]:
                    message = '\n'.join(message_lines[:-1]).strip()
                    message_lower = message.lower()
            
            # Step 2: Check if the configured signature appears in the message and remove it
            # This is critical - if the user's signature is in the message, remove it completely
            if signature_text:
                signature_lower = signature_text.lower()
                message_lower = message.lower()
                # Check if any part of the signature appears in the message
                signature_words = [word.strip() for word in signature_lower.split('\n') if word.strip()]
                for sig_word in signature_words:
                    if sig_word and sig_word in message_lower:
                        # Find where signature starts
                        sig_index = message_lower.find(sig_word)
                        if sig_index > len(message) * 0.6:  # Signature in last 40% of message
                            message = message[:sig_index].strip()
                            message_lower = message.lower()
                            break
            
            # Step 3: Split into lines and remove any line containing sender info from signature
            lines = message.split('\n')
            cleaned_lines = []
            
            # Build comprehensive list of signature keywords from the signature text
            # Extract all words from signature for detection
            signature_words = []
            for sig_line in signature_lines:
                # Split by common delimiters and add individual words
                words = sig_line.replace(',', ' ').replace('.', ' ').split()
                signature_words.extend([w.strip() for w in words if w.strip() and len(w.strip()) > 2])
            
            all_sender_indicators = signature_lines + signature_words + [
                "project manager", "atwebtechnologies", "743", "480", 
                "info@", "contact:", "phone:", "email:", "website:", "http", "www.", ".com",
                "faisal"  # Common name in signature
                "faisal"  # Common name that might appear
            ]
            
            for i, line in enumerate(lines):
                line_lower = line.lower().strip()
                
                # Skip empty lines that might be before signature
                if not line_lower and i > len(lines) * 0.7:  # Empty line in last 30% of message
                    continue
                
                # Check if this line contains any signature keyword
                contains_signature = any(keyword in line_lower for keyword in all_sender_indicators if keyword)
                
                # Check for URL patterns
                if 'http' in line_lower or 'www.' in line_lower or '.com' in line_lower:
                    if i > len(lines) * 0.6:  # URL in last 40% is likely signature
                        contains_signature = True
                
                # Check for phone number patterns
                if any(char.isdigit() for char in line_lower) and ('+' in line_lower or '(' in line_lower):
                    if i > len(lines) * 0.6:  # Phone in last 40% is likely signature
                        contains_signature = True
                
                # Check if line is just a name (common in signatures)
                if len(line_lower.split()) <= 2 and i > len(lines) * 0.7:  # Short line in last 30% might be name
                    # Check if it looks like a name (capitalized, no punctuation except comma)
                    if line and line[0].isupper() and not any(c in line_lower for c in ['@', 'http', 'www', '+', '(']):
                        contains_signature = True
                
                if contains_signature:
                    # Stop here - everything from this line onwards is signature
                    break
                
                cleaned_lines.append(line)
            
            message = '\n'.join(cleaned_lines).strip()
            
            # Step 3: Final cleanup - remove any remaining signature fragments
            # Remove lines that are just sender info
            final_lines = []
            for line in message.split('\n'):
                line_stripped = line.strip()
                if not line_stripped:
                    final_lines.append(line)
                    continue
                
                # Skip lines that look like signature components
                line_lower = line_stripped.lower()
                is_signature_line = (
                    any(keyword in line_lower for keyword in all_sender_indicators if keyword) or
                    (line_lower.startswith('+') and any(c.isdigit() for c in line_lower)) or
                    ('@' in line_lower and '.' in line_lower) or
                    ('http' in line_lower or 'www.' in line_lower)
                )
                
                if not is_signature_line:
                    final_lines.append(line)
            
            message = '\n'.join(final_lines).strip()
            
            # Step 4: Remove trailing empty lines
            message = message.rstrip()
            
            # Step 5: Final safety check - if message ends with signature-like content, remove it
            last_few_chars = message[-100:].lower() if len(message) > 100 else message.lower()
            if any(keyword in last_few_chars for keyword in ['faisal', 'project manager', 'atwebtechnologies', '743', 'info@']):
                # Find where signature likely starts and cut it off
                for keyword in ['faisal', 'project manager', 'atwebtechnologies']:
                    if keyword in message.lower():
                        idx = message.lower().rfind(keyword)
                        if idx > len(message) * 0.7:  # In last 30% of message
                            message = message[:idx].strip()
                            break

            # Ensure greeting formatting: blank line after "Hi Name,"
            message = enforce_greeting_line_break(message, name)
            
            print(f"Parsed for {company_name} - Subject: {subject[:50]}..., Message length: {len(message)}")
            
            if not subject or not message:
                print(f"Error for {company_name}: Empty subject or message. Subject: '{subject}', Message: '{message[:50]}'")
                print(f"Full response was: {original_content[:500]}")
                return None, None
            
            return subject, message
        except json.JSONDecodeError as e:
            print(f"JSON parsing error for {company_name}: {str(e)}")
            print(f"Content received: {content[:1000]}")
            
            # Fallback: try to extract manually
            subject = ''
            message = ''
            
            # Try to find subject with better regex
            subject_patterns = [
                r'"subject"\s*:\s*"([^"]+)"',
                r'"subject"\s*:\s*"((?:[^"\\]|\\.)*)"',
                r'subject["\']?\s*[:=]\s*["\']([^"\']+)["\']',
            ]
            for pattern in subject_patterns:
                subject_match = re.search(pattern, content, re.IGNORECASE)
                if subject_match:
                    subject = subject_match.group(1).replace('\\n', '\n').replace('\\"', '"').replace("\\'", "'")
                    break
            
            # Try to find message with better regex (handle multi-line)
            message_patterns = [
                r'"message"\s*:\s*"((?:[^"\\]|\\.)*)"',  # Handles escaped characters
                r'"message"\s*:\s*"([^"]+)"',
                r'message["\']?\s*[:=]\s*["\']((?:[^"\'\\]|\\.)*)["\']',
            ]
            for pattern in message_patterns:
                message_match = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
                if message_match:
                    message = message_match.group(1).replace('\\n', '\n').replace('\\"', '"').replace("\\'", "'")
                    break
            
            if subject and message:
                message = enforce_greeting_line_break(message, name)
                print(f"Extracted via regex for {company_name} - Subject: {subject[:50]}..., Message length: {len(message)}")
                return subject, message
            
            # Last resort: try line-by-line parsing
            lines = content.split('\n')
            for i, line in enumerate(lines):
                line_lower = line.lower()
                if 'subject' in line_lower and ':' in line:
                    parts = line.split(':', 1)
                    if len(parts) > 1:
                        subject = parts[1].strip().strip('"').strip("'").strip(',')
                elif 'message' in line_lower and ':' in line:
                    parts = line.split(':', 1)
                    if len(parts) > 1:
                        message = parts[1].strip().strip('"').strip("'").strip(',')
                        # Get remaining lines for multi-line message
                        for j in range(i + 1, len(lines)):
                            next_line = lines[j].strip()
                            if next_line and not next_line.startswith('{') and not next_line.startswith('}'):
                                message += ' ' + next_line.strip('"').strip("'").strip(',')
            
            if subject and message:
                message = enforce_greeting_line_break(message, name)
                print(f"Extracted via line parsing for {company_name}")
                return subject.strip(), message.strip()
            
            print(f"Failed to extract subject and message from response for {company_name}")
            print(f"Full content that failed to parse: {content[:1000]}")
            return None, None
        
    except Exception as e:
        print(f"Error in AI analysis: {str(e)}")
        traceback.print_exc()
        return None, None

@app.route('/api/process_contact', methods=['POST'])
def process_contact():
    """Process a single contact with AI"""
    try:
        data = request.json
        contact_id = data.get('contact_id')
        
        if not contact_id:
            return jsonify({'success': False, 'message': 'Contact ID required'})
        
        print(f"\n=== Processing Contact ID: {contact_id} ===")
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM contacts WHERE id = ?', (contact_id,))
        contact = cursor.fetchone()
        
        if not contact:
            conn.close()
            print(f"Contact {contact_id} not found")
            return jsonify({'success': False, 'message': 'Contact not found'})
        
        contact_dict = dict(contact)
        print(f"Contact: {contact_dict.get('name')} ({contact_dict.get('company_name')})")
        print(f"Website: {contact_dict.get('website_url')}")
        
        # Check if subject and message already exist
        if contact_dict.get('subject') and contact_dict.get('message'):
            existing_message = contact_dict.get('message')
            formatted_message = enforce_greeting_line_break(existing_message, contact_dict.get('name', ''))

            if formatted_message != existing_message:
                cursor.execute('''
                    UPDATE contacts
                    SET message = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (formatted_message, contact_id))
                conn.commit()
                contact_dict['message'] = formatted_message

            conn.close()
            print("Contact already processed")
            return jsonify({
                'success': True, 
                'message': 'Contact already processed',
                'subject': contact_dict.get('subject'),
                'message': contact_dict.get('message')
            })
        
        # Analyze with AI
        print("Calling analyze_website_with_ai...")
        subject, message = analyze_website_with_ai(
            contact_dict.get('website_url', ''),
            contact_dict.get('company_name', ''),
            contact_dict.get('name', ''),
            contact_dict.get('title', ''),
            contact_dict.get('industries', ''),
            contact_dict.get('keywords', ''),
            contact_dict.get('address', '')
        )
        
        print(f"Result - Subject: {subject}, Message: {message[:50] if message else 'None'}...")
        
        if not subject or not message:
            error_msg = 'Failed to generate content'
            if not subject:
                error_msg += ' (no subject)'
            if not message:
                error_msg += ' (no message)'
            print(f"ERROR: {error_msg}")
            print(f"DEBUG: subject type={type(subject)}, value={repr(subject)}")
            print(f"DEBUG: message type={type(message)}, value={repr(message[:100]) if message else None}")
            conn.close()
            return jsonify({
                'success': False, 
                'message': error_msg,
                'debug': {
                    'has_subject': bool(subject),
                    'has_message': bool(message),
                    'subject_type': str(type(subject)),
                    'message_type': str(type(message))
                }
            })
        
        # Update database
        cursor.execute('''
            UPDATE contacts 
            SET subject = ?, message = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (subject, message, contact_id))
        conn.commit()
        conn.close()
        
        print(f"SUCCESS: Contact {contact_id} processed successfully")
        print("=" * 50 + "\n")
        
        return jsonify({
            'success': True,
            'message': 'Contact processed successfully',
            'subject': subject,
            'message': message
        })
        
    except Exception as e:
        print(f"EXCEPTION in process_contact: {str(e)}")
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})

@app.route('/api/test_ai', methods=['GET', 'POST'])
@app.route('/api/test_api', methods=['GET', 'POST'])
def test_ai():
    """Test endpoint to verify OpenAI is working"""
    try:
        print("=== Testing OpenAI API ===")
        client = get_openai_client()
        if not client:
            print("ERROR: OpenAI client is None")
            return jsonify({
                'success': False, 
                'message': 'OpenAI client not available',
                'error': 'Client initialization failed'
            })
        
        print("OpenAI client created successfully")
        print("Making API call...")
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a helpful assistant. Always respond with valid JSON."},
                {"role": "user", "content": "Return JSON with subject and message: {\"subject\": \"Test Subject\", \"message\": \"Test Message\"}"}
            ],
            temperature=0.7,
            max_tokens=200,
            response_format={"type": "json_object"}
        )
        
        print(f"API call successful. Response type: {type(response)}")
        
        if not response.choices:
            return jsonify({
                'success': False,
                'message': 'No choices in response',
                'response_type': str(type(response))
            })
        
        content = response.choices[0].message.content
        print(f"Response content: {content}")
        
        parsed = json.loads(content)
        print("JSON parsing successful")
        
        return jsonify({
            'success': True,
            'message': 'OpenAI API is working!',
            'raw_response': content,
            'parsed': parsed,
            'client_status': 'initialized'
        })
    except Exception as e:
        error_msg = str(e)
        error_traceback = traceback.format_exc()
        print(f"ERROR in test_ai: {error_msg}")
        print(error_traceback)
        return jsonify({
            'success': False,
            'error': error_msg,
            'error_type': type(e).__name__,
            'traceback': error_traceback
        })

@app.route('/api/clear_contact', methods=['POST'])
def clear_contact():
    """Clear subject and message for a contact"""
    try:
        data = request.get_json()
        contact_id = data.get('contact_id')
        
        if not contact_id:
            return jsonify({'success': False, 'message': 'Contact ID is required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        # Clear subject and message
        cursor.execute('''
            UPDATE contacts 
            SET subject = NULL, message = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (contact_id,))
        conn.commit()
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'success': False, 'message': 'Contact not found'}), 404
        
        conn.close()
        return jsonify({
            'success': True,
            'message': 'Subject and message cleared successfully'
        })
        
    except Exception as e:
        print(f"Error clearing contact: {str(e)}")
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': f'Error: {str(e)}'
        }), 500

@app.route('/api/clear_all_subjects_messages', methods=['POST'])
def clear_all_subjects_messages():
    """Clear all subject and message fields from all contacts"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        # Clear all subjects and messages
        cursor.execute('''
            UPDATE contacts 
            SET subject = NULL, message = NULL, updated_at = CURRENT_TIMESTAMP
        ''')
        conn.commit()
        affected_rows = cursor.rowcount
        conn.close()
        
        return jsonify({
            'success': True,
            'message': f'Successfully cleared subject and message for {affected_rows} contacts'
        })
    except Exception as e:
        print(f"Error clearing all subjects and messages: {str(e)}")
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': f'Error: {str(e)}'
        }), 500

@app.route('/api/get_contacts_to_process', methods=['GET'])
def get_contacts_to_process():
    """Get list of contacts that need processing (empty subject or message)"""
    try:
        # Check if we should only process valid contacts (bounced = '-')
        valid_only = request.args.get('valid_only', 'false').lower() == 'true'
        
        conn = get_db()
        cursor = conn.cursor()
        
        if valid_only:
            # Only process valid contacts (bounced = '-')
            cursor.execute('''
                SELECT id, name, company_name, email, website_url, subject, message 
                FROM contacts 
                WHERE ((subject IS NULL OR subject = '') OR (message IS NULL OR message = ''))
                AND bounced = '-'
                ORDER BY id
            ''')
        else:
            # Process all contacts
            cursor.execute('''
                SELECT id, name, company_name, email, website_url, subject, message 
                FROM contacts 
                WHERE (subject IS NULL OR subject = '') OR (message IS NULL OR message = '')
                ORDER BY id
            ''')
        
        contacts = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return jsonify(contacts)
    except Exception as e:
        return jsonify({'error': str(e)})

@app.route('/api/get_contacts_to_check_bounce', methods=['GET'])
def get_contacts_to_check_bounce():
    """Get list of contacts that need bounce checking (have email addresses and haven't been checked yet)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, name, company_name, email 
            FROM contacts 
            WHERE email IS NOT NULL AND email != "" AND bounced IS NULL
            ORDER BY id
        ''')
        contacts = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return jsonify(contacts)
    except Exception as e:
        return jsonify({'error': str(e)})

@app.route('/api/get_contacts_to_send_batch', methods=['GET'])
def get_contacts_to_send_batch():
    """Get valid contacts ready for batched sending (unsent only)."""
    try:
        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, name, company_name, email, subject, message
            FROM contacts
            WHERE bounced = '-'
              AND sent = 0
              AND email IS NOT NULL AND email != ''
              AND subject IS NOT NULL AND subject != ''
              AND message IS NOT NULL AND message != ''
            ORDER BY id ASC
        ''')
        contacts = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return jsonify(contacts)
    except Exception as e:
        return jsonify({'error': str(e)})

@app.route('/send-batch')
def send_batch():
    """Separate tab for sending valid contacts in delayed batches."""
    try:
        conn = get_db()
        cursor = conn.cursor()

        search = request.args.get('search', '').strip()
        page = int(request.args.get('page', 1))
        per_page = 50

        if search:
            cursor.execute('''
                SELECT * FROM contacts
                WHERE bounced = '-'
                  AND sent = 0
                  AND email IS NOT NULL AND email != ''
                  AND subject IS NOT NULL AND subject != ''
                  AND message IS NOT NULL AND message != ''
                  AND (email LIKE ? OR name LIKE ? OR company_name LIKE ? OR title LIKE ?)
                ORDER BY id ASC
                LIMIT ? OFFSET ?
            ''', (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%', per_page, (page - 1) * per_page))
            contacts = [dict(row) for row in cursor.fetchall()]

            cursor.execute('''
                SELECT COUNT(*) FROM contacts
                WHERE bounced = '-'
                  AND sent = 0
                  AND email IS NOT NULL AND email != ''
                  AND subject IS NOT NULL AND subject != ''
                  AND message IS NOT NULL AND message != ''
                  AND (email LIKE ? OR name LIKE ? OR company_name LIKE ? OR title LIKE ?)
            ''', (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%'))
            total_count = cursor.fetchone()[0]
        else:
            cursor.execute('''
                SELECT * FROM contacts
                WHERE bounced = '-'
                  AND sent = 0
                  AND email IS NOT NULL AND email != ''
                  AND subject IS NOT NULL AND subject != ''
                  AND message IS NOT NULL AND message != ''
                ORDER BY id ASC
                LIMIT ? OFFSET ?
            ''', (per_page, (page - 1) * per_page))
            contacts = [dict(row) for row in cursor.fetchall()]

            cursor.execute('''
                SELECT COUNT(*) FROM contacts
                WHERE bounced = '-'
                  AND sent = 0
                  AND email IS NOT NULL AND email != ''
                  AND subject IS NOT NULL AND subject != ''
                  AND message IS NOT NULL AND message != ''
            ''')
            total_count = cursor.fetchone()[0]

        cursor.execute('''
            SELECT COUNT(*) FROM contacts
            WHERE bounced = '-'
              AND sent = 1
              AND email IS NOT NULL AND email != ''
        ''')
        sent_valid_count = cursor.fetchone()[0]

        conn.close()

        total_pages = (total_count + per_page - 1) // per_page
        return render_template(
            'send_batch.html',
            contacts=contacts,
            search=search,
            page=page,
            total_pages=total_pages,
            total_count=total_count,
            sent_valid_count=sent_valid_count
        )
    except Exception as e:
        print(f"Error loading send batch page: {str(e)}")
        traceback.print_exc()
        flash(f'Error loading send batch page: {str(e)}', 'error')
        return redirect(url_for('list_valid_contacts'))

@app.route('/contacts')
def list_contacts():
    """Display all contacts from database"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        # Get search and pagination parameters
        search = request.args.get('search', '').strip()
        page = int(request.args.get('page', 1))
        per_page = 50
        
        # Build query - sort by subject column ascending
        if search:
            cursor.execute('''
                SELECT * FROM contacts 
                WHERE email LIKE ? OR name LIKE ? OR company_name LIKE ? OR title LIKE ?
                ORDER BY subject DESC
                LIMIT ? OFFSET ?
            ''', (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%', per_page, (page - 1) * per_page))
            contacts = [dict(row) for row in cursor.fetchall()]
            
            # Get total count for pagination
            cursor.execute('''
                SELECT COUNT(*) FROM contacts 
                WHERE email LIKE ? OR name LIKE ? OR company_name LIKE ? OR title LIKE ?
            ''', (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%'))
            total_count = cursor.fetchone()[0]
        else:
            cursor.execute('''
                SELECT * FROM contacts 
                ORDER BY subject DESC
                LIMIT ? OFFSET ?
            ''', (per_page, (page - 1) * per_page))
            contacts = [dict(row) for row in cursor.fetchall()]
            
            cursor.execute('SELECT COUNT(*) FROM contacts')
            total_count = cursor.fetchone()[0]
        
        # Count contacts that need processing
        cursor.execute('''
            SELECT COUNT(*) FROM contacts 
            WHERE (subject IS NULL OR subject = '') OR (message IS NULL OR message = '')
        ''')
        needs_processing = cursor.fetchone()[0]
        
        # Count contacts that need bounce checking (have email but not checked yet)
        cursor.execute('''
            SELECT COUNT(*) FROM contacts 
            WHERE email IS NOT NULL AND email != "" AND bounced IS NULL
        ''')
        needs_bounce_check = cursor.fetchone()[0]
        
        conn.close()
        
        total_pages = (total_count + per_page - 1) // per_page
        
        return render_template('list_contacts.html', 
                             contacts=contacts, 
                             search=search,
                             page=page,
                             total_pages=total_pages,
                             total_count=total_count,
                             needs_processing=needs_processing,
                             needs_bounce_check=needs_bounce_check,
                             show_bounced=True)
    except Exception as e:
        flash(f'Error loading contacts: {str(e)}', 'error')
        return redirect(url_for('upload_csv'))

@app.route('/valid-contacts')
def list_valid_contacts():
    """Display contacts that have been bounce checked and are valid (bounced = '-')"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        # Get search and pagination parameters
        search = request.args.get('search', '').strip()
        page = int(request.args.get('page', 1))
        per_page = 50
        
        # Build query - only show contacts that have been checked and are valid (bounced = '-')
        if search:
            cursor.execute('''
                SELECT * FROM contacts 
                WHERE (email LIKE ? OR name LIKE ? OR company_name LIKE ? OR title LIKE ?)
                AND bounced = '-'
                ORDER BY subject DESC
                LIMIT ? OFFSET ?
            ''', (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%', per_page, (page - 1) * per_page))
            contacts = [dict(row) for row in cursor.fetchall()]
            
            # Get total count for pagination
            cursor.execute('''
                SELECT COUNT(*) FROM contacts 
                WHERE (email LIKE ? OR name LIKE ? OR company_name LIKE ? OR title LIKE ?)
                AND bounced = '-'
            ''', (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%'))
            total_count = cursor.fetchone()[0]
        else:
            cursor.execute('''
                SELECT * FROM contacts 
                WHERE bounced = '-'
                ORDER BY subject DESC
                LIMIT ? OFFSET ?
            ''', (per_page, (page - 1) * per_page))
            contacts = [dict(row) for row in cursor.fetchall()]
            
            cursor.execute('SELECT COUNT(*) FROM contacts WHERE bounced = "-"')
            total_count = cursor.fetchone()[0]
        
        # Count contacts that need processing (only for valid checked contacts)
        cursor.execute('''
            SELECT COUNT(*) FROM contacts 
            WHERE ((subject IS NULL OR subject = '') OR (message IS NULL OR message = ''))
            AND bounced = '-'
        ''')
        needs_processing = cursor.fetchone()[0]
        
        # Count contacts that need bounce checking (have email but not checked yet)
        cursor.execute('''
            SELECT COUNT(*) FROM contacts 
            WHERE email IS NOT NULL AND email != "" AND bounced IS NULL
        ''')
        needs_bounce_check = cursor.fetchone()[0]
        
        conn.close()
        
        total_pages = (total_count + per_page - 1) // per_page
        
        return render_template('list_contacts.html', 
                             contacts=contacts, 
                             search=search,
                             page=page,
                             total_pages=total_pages,
                             total_count=total_count,
                             needs_processing=needs_processing,
                             needs_bounce_check=needs_bounce_check,
                             show_bounced=False)
    except Exception as e:
        print(f"Error listing valid contacts: {str(e)}")
        traceback.print_exc()
        flash(f'Error loading valid contacts: {str(e)}', 'error')
        return redirect(url_for('list_contacts'))

TRACKING_PIXEL = base64.b64decode(
    'R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
)

@app.route('/track/<token>.png')
def track_open(token):
    """Serve a 1x1 transparent pixel and record the email open."""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE sent_emails
            SET opened = 1,
                opened_at = COALESCE(opened_at, CURRENT_TIMESTAMP),
                open_count = open_count + 1
            WHERE tracking_token = ?
        ''', (token,))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Error recording email open: {e}")

    return Response(TRACKING_PIXEL, mimetype='image/gif',
                    headers={
                        'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
                        'Pragma': 'no-cache',
                        'Expires': '0'
                    })


@app.route('/sent-emails')
def sent_emails_page():
    """Display all sent emails with open/delivery status."""
    try:
        conn = get_db()
        cursor = conn.cursor()

        search = request.args.get('search', '').strip()
        page = int(request.args.get('page', 1))
        per_page = 50

        base_query = '''
            FROM sent_emails se
            LEFT JOIN contacts c ON se.contact_id = c.id
        '''

        if search:
            where = '''
                WHERE se.to_email LIKE ? OR se.subject LIKE ?
                   OR c.name LIKE ? OR c.company_name LIKE ?
            '''
            params = (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%')

            cursor.execute(f'''
                SELECT se.*, c.name AS contact_name, c.company_name,
                       COALESCE(se.body, c.message) AS email_body
                {base_query} {where}
                ORDER BY se.sent_at DESC
                LIMIT ? OFFSET ?
            ''', params + (per_page, (page - 1) * per_page))
            emails = [dict(row) for row in cursor.fetchall()]

            cursor.execute(f'SELECT COUNT(*) {base_query} {where}', params)
            total_count = cursor.fetchone()[0]
        else:
            cursor.execute(f'''
                SELECT se.*, c.name AS contact_name, c.company_name,
                       COALESCE(se.body, c.message) AS email_body
                {base_query}
                ORDER BY se.sent_at DESC
                LIMIT ? OFFSET ?
            ''', (per_page, (page - 1) * per_page))
            emails = [dict(row) for row in cursor.fetchall()]

            cursor.execute(f'SELECT COUNT(*) {base_query}')
            total_count = cursor.fetchone()[0]

        cursor.execute('SELECT COUNT(*) FROM sent_emails WHERE opened = 1')
        opened_count = cursor.fetchone()[0]

        cursor.execute('SELECT COUNT(*) FROM sent_emails')
        total_sent = cursor.fetchone()[0]

        conn.close()

        total_pages = (total_count + per_page - 1) // per_page

        return render_template(
            'sent_emails.html',
            emails=emails,
            search=search,
            page=page,
            total_pages=total_pages,
            total_count=total_count,
            opened_count=opened_count,
            total_sent=total_sent
        )
    except Exception as e:
        print(f"Error loading sent emails: {e}")
        traceback.print_exc()
        flash(f'Error loading sent emails: {str(e)}', 'error')
        return redirect(url_for('index'))


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

