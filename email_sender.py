#!/usr/bin/env python3
"""
Free SMTP Email Sender System
A comprehensive tool to send emails using free SMTP providers
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import webbrowser
import json
import os
from typing import Dict, List, Optional

class EmailSenderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Free SMTP Email Sender")
        self.root.geometry("1200x800")
        self.root.configure(bg='#f0f0f0')
        
        # Load SMTP providers
        self.providers = self.load_providers()
        
        # Current SMTP configuration
        self.current_config = {}
        
        self.create_widgets()
        
    def load_providers(self) -> List[Dict]:
        """Load SMTP providers from JSON file"""
        try:
            with open('smtp_providers.json', 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            # Return default providers if file doesn't exist
            return self.get_default_providers()
    
    def get_default_providers(self) -> List[Dict]:
        """Get default list of SMTP providers"""
        return [
            {
                "name": "Mailchimp",
                "smtp_server": "smtp.mandrillapp.com",
                "smtp_port": 587,
                "security": "TLS",
                "website": "https://mailchimp.com/developer/transactional/docs/smtp-integration/",
                "notes": "Mailchimp Mandrill SMTP service"
            }
        ]
    
    def create_widgets(self):
        """Create the main GUI widgets"""
        # Create notebook for tabs
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Tab 1: Provider List
        providers_frame = ttk.Frame(notebook)
        notebook.add(providers_frame, text="SMTP Providers")
        self.create_providers_tab(providers_frame)
        
        # Tab 2: Configure SMTP
        config_frame = ttk.Frame(notebook)
        notebook.add(config_frame, text="Configure SMTP")
        self.create_config_tab(config_frame)
        
        # Tab 3: Send Email
        send_frame = ttk.Frame(notebook)
        notebook.add(send_frame, text="Send Email")
        self.create_send_tab(send_frame)
    
    def create_providers_tab(self, parent):
        """Create the providers list tab"""
        # Search frame
        search_frame = ttk.Frame(parent)
        search_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Label(search_frame, text="Search:").pack(side=tk.LEFT, padx=5)
        self.search_var = tk.StringVar()
        self.search_var.trace('w', self.filter_providers)
        search_entry = ttk.Entry(search_frame, textvariable=self.search_var, width=30)
        search_entry.pack(side=tk.LEFT, padx=5)
        
        # Treeview for providers
        tree_frame = ttk.Frame(parent)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # Scrollbars
        vsb = ttk.Scrollbar(tree_frame, orient="vertical")
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal")
        
        # Treeview
        columns = ("Name", "SMTP Server", "Port", "Security", "Notes")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", 
                                 yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        
        vsb.config(command=self.tree.yview)
        hsb.config(command=self.tree.xview)
        
        # Configure columns
        self.tree.heading("Name", text="Provider Name")
        self.tree.heading("SMTP Server", text="SMTP Server")
        self.tree.heading("Port", text="Port")
        self.tree.heading("Security", text="Security")
        self.tree.heading("Notes", text="Notes")
        
        self.tree.column("Name", width=150)
        self.tree.column("SMTP Server", width=200)
        self.tree.column("Port", width=80)
        self.tree.column("Security", width=100)
        self.tree.column("Notes", width=300)
        
        # Pack scrollbars and tree
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        
        # Action buttons frame
        action_frame = ttk.Frame(parent)
        action_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Button(action_frame, text="Open Documentation", 
                  command=self.open_documentation).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="Use This Provider", 
                  command=self.use_provider).pack(side=tk.LEFT, padx=5)
        
        # Populate tree
        self.populate_providers()
    
    def populate_providers(self):
        """Populate the providers treeview"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        for provider in self.providers:
            self.tree.insert("", tk.END, values=(
                provider["name"],
                provider["smtp_server"],
                provider["smtp_port"],
                provider["security"],
                provider["notes"]
            ), tags=(provider["website"],))
    
    def filter_providers(self, *args):
        """Filter providers based on search"""
        search_term = self.search_var.get().lower()
        for item in self.tree.get_children():
            values = self.tree.item(item, "values")
            if search_term in " ".join(values).lower():
                self.tree.item(item, open=True)
            else:
                self.tree.item(item, open=False)
    
    def open_documentation(self):
        """Open provider documentation in browser"""
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("No Selection", "Please select a provider first")
            return
        
        item = selected[0]
        tags = self.tree.item(item, "tags")
        if tags:
            webbrowser.open(tags[0])
        else:
            messagebox.showinfo("No URL", "No documentation URL available for this provider")
    
    def use_provider(self):
        """Load selected provider into configuration"""
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("No Selection", "Please select a provider first")
            return
        
        item = selected[0]
        values = self.tree.item(item, "values")
        provider_name = values[0]
        
        # Find provider in list
        provider = next((p for p in self.providers if p["name"] == provider_name), None)
        if provider:
            # Switch to config tab and populate
            self.load_provider_to_config(provider)
            messagebox.showinfo("Provider Loaded", 
                              f"{provider_name} settings loaded. Please fill in your credentials.")
    
    def create_config_tab(self, parent):
        """Create the SMTP configuration tab"""
        config_inner = ttk.Frame(parent)
        config_inner.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
        
        # Provider selection
        ttk.Label(config_inner, text="Provider Name:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.provider_name_var = tk.StringVar()
        ttk.Entry(config_inner, textvariable=self.provider_name_var, width=40, 
                 state='readonly').grid(row=0, column=1, pady=5, padx=10)
        
        # SMTP Server
        ttk.Label(config_inner, text="SMTP Server:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.smtp_server_var = tk.StringVar()
        ttk.Entry(config_inner, textvariable=self.smtp_server_var, width=40).grid(row=1, column=1, pady=5, padx=10)
        
        # Port
        ttk.Label(config_inner, text="Port:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.port_var = tk.StringVar()
        ttk.Entry(config_inner, textvariable=self.port_var, width=40).grid(row=2, column=1, pady=5, padx=10)
        
        # Security
        ttk.Label(config_inner, text="Security:").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.security_var = tk.StringVar(value="TLS")
        security_combo = ttk.Combobox(config_inner, textvariable=self.security_var, 
                                     values=["TLS", "SSL", "None"], width=37, state='readonly')
        security_combo.grid(row=3, column=1, pady=5, padx=10)
        
        # Email
        ttk.Label(config_inner, text="Your Email:").grid(row=4, column=0, sticky=tk.W, pady=5)
        self.email_var = tk.StringVar()
        ttk.Entry(config_inner, textvariable=self.email_var, width=40).grid(row=4, column=1, pady=5, padx=10)
        
        # Password/API Key
        ttk.Label(config_inner, text="Password/API Key:").grid(row=5, column=0, sticky=tk.W, pady=5)
        self.password_var = tk.StringVar()
        password_entry = ttk.Entry(config_inner, textvariable=self.password_var, width=40, show="*")
        password_entry.grid(row=5, column=1, pady=5, padx=10)
        
        # Test connection button
        ttk.Button(config_inner, text="Test Connection", 
                  command=self.test_connection).grid(row=6, column=0, columnspan=2, pady=20)
        
        # Status label
        self.config_status_label = ttk.Label(config_inner, text="", foreground="green")
        self.config_status_label.grid(row=7, column=0, columnspan=2, pady=5)
        
        # Help text
        help_text = """
Instructions:
1. Select a provider from the "SMTP Providers" tab and click "Use This Provider"
2. Fill in your email address and password/API key
3. For Gmail: Enable 2FA and create an App Password
4. For other services: Check their documentation for SMTP credentials
5. Click "Test Connection" to verify your settings
        """
        ttk.Label(config_inner, text=help_text, justify=tk.LEFT).grid(row=8, column=0, columnspan=2, pady=10)
    
    def load_provider_to_config(self, provider):
        """Load provider settings into configuration tab"""
        self.provider_name_var.set(provider["name"])
        self.smtp_server_var.set(provider["smtp_server"])
        self.port_var.set(str(provider["smtp_port"]))
        self.security_var.set(provider["security"])
    
    def test_connection(self):
        """Test SMTP connection"""
        try:
            server = self.smtp_server_var.get()
            port = int(self.port_var.get())
            email = self.email_var.get()
            password = self.password_var.get()
            security = self.security_var.get()
            
            if not all([server, port, email, password]):
                messagebox.showerror("Missing Info", "Please fill in all fields")
                return
            
            # Test connection
            if security == "TLS":
                smtp = smtplib.SMTP(server, port)
                smtp.starttls()
            elif security == "SSL":
                smtp = smtplib.SMTP_SSL(server, port)
            else:
                smtp = smtplib.SMTP(server, port)
            
            smtp.login(email, password)
            smtp.quit()
            
            # Save configuration
            self.current_config = {
                "server": server,
                "port": port,
                "email": email,
                "password": password,
                "security": security
            }
            
            self.config_status_label.config(text="✓ Connection successful!", foreground="green")
            messagebox.showinfo("Success", "Connection test successful!")
            
        except Exception as e:
            self.config_status_label.config(text=f"✗ Connection failed: {str(e)}", foreground="red")
            messagebox.showerror("Connection Failed", f"Could not connect:\n{str(e)}")
    
    def create_send_tab(self, parent):
        """Create the send email tab"""
        send_inner = ttk.Frame(parent)
        send_inner.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
        
        # To
        ttk.Label(send_inner, text="To:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.to_var = tk.StringVar()
        ttk.Entry(send_inner, textvariable=self.to_var, width=50).grid(row=0, column=1, pady=5, padx=10, sticky=tk.W+tk.E)
        
        # Subject
        ttk.Label(send_inner, text="Subject:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.subject_var = tk.StringVar()
        ttk.Entry(send_inner, textvariable=self.subject_var, width=50).grid(row=1, column=1, pady=5, padx=10, sticky=tk.W+tk.E)
        
        # Body
        ttk.Label(send_inner, text="Message:").grid(row=2, column=0, sticky=tk.NW, pady=5)
        self.body_text = scrolledtext.ScrolledText(send_inner, width=50, height=15, wrap=tk.WORD)
        self.body_text.grid(row=2, column=1, pady=5, padx=10, sticky=tk.W+tk.E+tk.N+tk.S)
        
        # Send button
        ttk.Button(send_inner, text="Send Email", command=self.send_email).grid(row=3, column=0, columnspan=2, pady=20)
        
        # Status label
        self.send_status_label = ttk.Label(send_inner, text="", foreground="green")
        self.send_status_label.grid(row=4, column=0, columnspan=2, pady=5)
        
        # Configure grid weights
        send_inner.grid_columnconfigure(1, weight=1)
        send_inner.grid_rowconfigure(2, weight=1)
    
    def send_email(self):
        """Send email using configured SMTP"""
        if not self.current_config:
            messagebox.showerror("No Configuration", 
                               "Please configure SMTP settings first and test the connection.")
            return
        
        to_email = self.to_var.get()
        subject = self.subject_var.get()
        body = self.body_text.get("1.0", tk.END).strip()
        
        if not to_email or not subject or not body:
            messagebox.showerror("Missing Info", "Please fill in To, Subject, and Message fields")
            return
        
        try:
            # Create message
            msg = MIMEMultipart()
            msg['From'] = self.current_config["email"]
            msg['To'] = to_email
            msg['Subject'] = subject
            msg.attach(MIMEText(body, 'plain'))
            
            # Connect and send
            server = self.current_config["server"]
            port = self.current_config["port"]
            security = self.current_config["security"]
            
            if security == "TLS":
                smtp = smtplib.SMTP(server, port)
                smtp.starttls()
            elif security == "SSL":
                smtp = smtplib.SMTP_SSL(server, port)
            else:
                smtp = smtplib.SMTP(server, port)
            
            smtp.login(self.current_config["email"], self.current_config["password"])
            smtp.send_message(msg)
            smtp.quit()
            
            self.send_status_label.config(text="✓ Email sent successfully!", foreground="green")
            messagebox.showinfo("Success", "Email sent successfully!")
            
            # Clear fields
            self.to_var.set("")
            self.subject_var.set("")
            self.body_text.delete("1.0", tk.END)
            
        except Exception as e:
            self.send_status_label.config(text=f"✗ Failed to send: {str(e)}", foreground="red")
            messagebox.showerror("Send Failed", f"Could not send email:\n{str(e)}")


def main():
    root = tk.Tk()
    app = EmailSenderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

