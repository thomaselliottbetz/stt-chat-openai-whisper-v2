# Security Guidelines

This document provides comprehensive security best practices for deploying, configuring,
and maintaining the Speech-to-Text Chat Application. Adherence to these guidelines is
essential for protecting sensitive data and ensuring secure operation in production
environments.

## ⚠️ Important Security Notes

### Never Commit Sensitive Data

**DO NOT commit the following to version control:**
- `fastapi.env` or any `.env` files with actual values
- Database files (`.db`, `.sqlite`, etc.)
- Any files containing secrets, API keys, or credentials
- Systemd service files with hardcoded paths (review before committing)
- Deployment scripts with server-specific information

### Environment Variables

All sensitive configuration is managed via environment variables:

**Required in `fastapi.env` (create from `.env.template`):**
- `SHARED_SECRET` - Strong random secret for internal API authentication
- `MODAL_SHARED_SECRET` - Shared secret for Modal service authentication
- `MODAL_URL` - Modal endpoint URL (obtained after deployment)
- `DATABASE_PATH` - Path to SQLite database file
- `ADMIN_USERNAME` - Admin username (default: "admin")

**Generate secure secrets:**
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Modal Secrets

Modal secrets are managed separately via Modal CLI:
```bash
modal secret create stt-secrets MODAL_SHARED_SECRET=<your-secret>
```

The Modal app reads `MODAL_SHARED_SECRET` from the Modal secret named `stt-secrets`, not from environment variables.

### File Permissions

On production servers, ensure proper file permissions:
```bash
# Environment file - readable only by owner
chmod 600 /opt/transcribe/fastapi.env

# Database file - readable/writable only by owner
chmod 600 /opt/transcribe/db/chatdatabase.db

# Application files - readable by all, writable by owner
chmod 644 /opt/transcribe/app.py
```

### Database Security

- Database contains hashed passwords (bcrypt) - never commit database files
- Session tokens are stored in database - keep database file secure
- Regular backups recommended, but store backups securely

### API Security

- All API endpoints require authentication via session token
- Session tokens expire after 30 days (enforced server-side)
- Expired sessions are automatically deleted from database
- Shared secret authentication between FastAPI and Modal service

### Deployment Security

1. **Review before committing:**
   - Systemd service files may contain server-specific paths
   - Deployment scripts may contain server-specific information
   - Documentation may reference your actual domain (use placeholders)

2. **Use `.gitignore`:**
   - All sensitive files are in `.gitignore`
   - Never force-add ignored files

3. **Environment separation:**
   - Use different secrets for development and production
   - Never use production secrets in development

### Code Review Checklist

Before pushing to public repository:
- [ ] No hardcoded secrets or credentials
- [ ] No database files committed
- [ ] No `.env` files with real values
- [ ] All placeholders clearly marked (e.g., `$MODAL_URL`, `example.com`)
- [ ] Documentation uses placeholders, not real values
- [ ] `.gitignore` is up to date

### Incident Response

If secrets are accidentally committed:
1. **Immediately rotate all secrets:**
   - Generate new `SHARED_SECRET`
   - Generate new `MODAL_SHARED_SECRET`
   - Update Modal secret: `modal secret create stt-secrets MODAL_SHARED_SECRET=<new-secret>`
   - Update `fastapi.env` on all servers

2. **Remove from git history** (if caught early):
   ```bash
   git filter-branch --force --index-filter \
     "git rm --cached --ignore-unmatch fastapi.env" \
     --prune-empty --tag-name-filter cat -- --all
   ```

3. **Force push** (coordinate with team):
   ```bash
   git push origin --force --all
   ```

### Best Practices

1. **Secret Management:**
   - Use strong, randomly generated secrets
   - Rotate secrets periodically
   - Use different secrets per environment

2. **Access Control:**
   - Limit file system access to application files
   - Use least-privilege principle for service accounts
   - Regularly audit file permissions

3. **Monitoring:**
   - Monitor application logs for authentication failures
   - Set up alerts for suspicious activity
   - Regularly review session expiration logs

4. **Updates:**
   - Keep dependencies updated
   - Review security advisories
   - Test updates in development first

