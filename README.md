# Free SMTP Email Sender System

A comprehensive web-based Python application for sending emails using free SMTP providers. This system includes a beautiful web interface with a list of 50+ free SMTP providers and email sending services.

## Features

- **50+ Free SMTP Providers**: Comprehensive list of free email service providers
- **Modern Web Interface**: Beautiful, responsive web UI that works on any device
- **Easy Configuration**: Simple interface to configure SMTP settings
- **Connection Testing**: Test your SMTP connection before sending emails
- **One-by-One Sending**: Send emails individually with a user-friendly interface
- **Provider Documentation**: Direct links to provider documentation for setup help
- **Search Functionality**: Search through providers quickly
- **No Desktop Dependencies**: Works without tkinter or other GUI libraries

## Requirements

- Python 3.6 or higher
- Flask (will be installed automatically)

## Installation

1. Install dependencies:
   ```bash
   pip3 install -r requirements.txt
   ```

2. That's it! No other setup needed.

## Usage

1. Start the web server:
   ```bash
   python3 app.py
   ```
   
   Or use the quick start script:
   ```bash
   ./run.sh
   ```

2. Open your web browser and go to:
   ```
   http://localhost:5000
   ```

3. **Step 1: Select a Provider**
   - Browse or search through 50+ free SMTP providers
   - Click "Docs" to view provider documentation
   - Click "Use" to load provider settings

4. **Step 2: Configure SMTP**
   - Go to "Configure SMTP" tab
   - Select a provider from dropdown or fill manually
   - Enter your email address and password/API key
   - For Gmail: Enable 2FA and create an App Password
   - Click "Test Connection" to verify your settings

5. **Step 3: Send Email**
   - Go to "Send Email" tab
   - Enter recipient email, subject, and message
   - Click "Send Email"

## Popular Free Providers

### Gmail
- **Setup**: Enable 2-Factor Authentication, then create an App Password
- **SMTP Server**: smtp.gmail.com
- **Port**: 587
- **Security**: TLS
- **Documentation**: Click "Docs" button in the providers list

### SendGrid
- **Setup**: Sign up at sendgrid.com, get API key
- **SMTP Server**: smtp.sendgrid.net
- **Port**: 587
- **Security**: TLS
- **Free Tier**: 100 emails/day
- **Username**: "apikey" (use your API key as password)

### Mailgun
- **Setup**: Sign up at mailgun.com, get SMTP credentials
- **SMTP Server**: smtp.mailgun.org
- **Port**: 587
- **Security**: TLS
- **Free Tier**: 5,000 emails/month

### Amazon SES
- **Setup**: AWS account required, verify email/domain
- **SMTP Server**: email-smtp.us-east-1.amazonaws.com
- **Port**: 587
- **Security**: TLS
- **Free Tier**: 62,000 emails/month (first year)

### Brevo (Sendinblue)
- **Setup**: Sign up at brevo.com, get SMTP credentials
- **SMTP Server**: smtp-relay.brevo.com
- **Port**: 587
- **Security**: TLS
- **Free Tier**: 300 emails/day

## Provider Setup Guides

### Gmail Setup
1. Go to your Google Account settings
2. Enable 2-Step Verification
3. Go to App Passwords
4. Create a new app password for "Mail"
5. Use this password (not your regular Gmail password) in the application

### SendGrid Setup
1. Sign up at https://sendgrid.com
2. Verify your email address
3. Go to Settings > API Keys
4. Create an API key with "Mail Send" permissions
5. In the application:
   - Email: Your SendGrid email
   - Password: Your API key
   - Note: Some clients may require username "apikey"

### Mailgun Setup
1. Sign up at https://www.mailgun.com
2. Verify your email/domain
3. Go to Sending > Domain Settings > SMTP credentials
4. Use the provided SMTP username and password

## Troubleshooting

### Connection Failed
- Verify your email and password/API key are correct
- Check if 2FA is enabled (for Gmail, use App Password)
- Ensure your firewall allows SMTP connections
- Some providers require account verification first
- Try different ports (587 for TLS, 465 for SSL, 25 for unencrypted)

### Email Not Sending
- Make sure you've tested the connection successfully
- Check spam folder - emails might be filtered
- Verify recipient email address is correct
- Some providers have daily/monthly limits
- Check provider's sending limits in their dashboard

### Gmail Issues
- Must use App Password, not regular password
- 2FA must be enabled
- "Less secure app access" is no longer supported
- If still failing, try enabling "Allow less secure apps" (if available) or use OAuth2

### Port Issues
- Port 587: Usually for TLS/STARTTLS
- Port 465: Usually for SSL
- Port 25: Usually unencrypted (often blocked by ISPs)
- Try port 2525 as alternative for some providers

## Notes

- This application sends emails one at a time
- Each provider has different free tier limits
- Some providers require account verification before sending
- Always test your connection before sending important emails
- Respect email sending limits to avoid account suspension
- The web interface works on desktop, tablet, and mobile devices

## File Structure

```
email-sender/
├── app.py                  # Main Flask application
├── smtp_providers.json     # Provider database
├── requirements.txt        # Python dependencies
├── run.sh                  # Quick start script
├── templates/              # HTML templates
│   ├── base.html          # Base template
│   ├── index.html         # Providers list page
│   ├── configure.html     # SMTP configuration page
│   └── send.html          # Email sending page
└── README.md              # This file
```

## Accessing from Other Devices

The server runs on `0.0.0.0:5000` by default, which means you can access it from other devices on your network:

1. Find your computer's IP address:
   - Mac/Linux: `ifconfig | grep "inet "`
   - Windows: `ipconfig`

2. On another device, open browser and go to:
   ```
   http://YOUR_IP_ADDRESS:5000
   ```

## Stopping the Server

Press `Ctrl+C` in the terminal where the server is running.

## License

This project is provided as-is for educational and personal use.

## Disclaimer

This tool is for legitimate email sending purposes only. Always comply with:
- CAN-SPAM Act (US)
- GDPR (EU)
- Your local email regulations
- Provider terms of service

Do not use for spam or unsolicited emails.

# Required:

- Uploaded csv should save in database for the listing show later as well.
- Uploaded csv when insert into database, remove the dublicate items, also remove the already inserted items.
- In the table, should have the send email column as well, when click on that
should open the send email page, where the email should auto populate, and send email via getting the subject descrption like that.
- 