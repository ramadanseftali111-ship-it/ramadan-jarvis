# Versioning Strategy - RAMADAN J.A.R.V.I.S.

**Last Updated**: 2026-12-14  
**Version**: v0.3.0 (Current Stable)  
**Status**: SQLite era established  

---

## Overview

RAMADAN J.A.R.V.I.S. uses **Semantic Versioning 2.0.0**:

```
MAJOR.MINOR.PATCH

v0.3.0
 ↓    ↓    ↓
 |    |    └─ Patch: Bug fixes, security patches
 |    └────── Minor: New features, non-breaking changes
 └─────────── Major: Breaking changes, major releases
```

---

## Current Version History

### v0.3.0 (Current - 2026-12-14)
- **Status**: ✅ STABLE
- **Build**: #117 (04c29c58)
- **Platform**: Windows x64
- **Artifact**: Setup.exe (52.7 MB)
- **Backend**: SQLite + FastAPI
- **UI**: React + Vite
- **Features**:
  - SQLite database integration
  - Improved error logging
  - Tauri updater plugin (Phase 1)
  - Performance optimizations
  - Rust lifetime issues fixed

### v0.2.0 and Earlier
- **Status**: ⚠️ DEPRECATED (Legacy MongoDB)
- **Migration Path**: Manual backup + reinstall v0.3.0

---

## Git Tag Strategy

### Tag Naming Convention

```
v{MAJOR}.{MINOR}.{PATCH}

Examples:
  v0.3.0  ✅
  v0.4.0  ✅
  v1.0.0  ✅
  v2.3.1  ✅
```

### Tag Creation (GitHub Release)

Tags are created automatically when a Release is published:

```bash
# GitHub automatically creates tag
# Manual creation (if needed):
git tag -a v0.3.0 -m "v0.3.0 - SQLite stable"
git push origin v0.3.0
```

### Tag Lifecycle

```
Develop → Commit → Git Tag → GitHub Release
                    ↓
               v0.3.0 (created)
               v0.3.1 (created)
               v0.4.0 (created)
```

---

## Branching & Release Process

### Main Branch (Production)

```
main
├─ commit: 04c29c58 (v0.3.0 Release Point)
├─ tag: v0.3.0 (Release Tag)
├─ Release: GitHub Releases (Published)
└─ Artifact: Setup.exe (52.7 MB)
```

### Development (Feature Branches)

```
feature/new-feature
  ↓
Pull Request
  ↓
Review & Test
  ↓
Merge to main
  ↓
Tag v0.4.0 (new minor)
  ↓
Release to GitHub
```

---

## Release Schedule & Triggers

### Automatic Release Trigger

**Push to main** → **GitHub Actions** → **Build & Create DRAFT Release**

```yaml
on:
  push:
    branches: [main]
    # Only if desktop/* or backend/* or frontend/* changed
```

### Manual Release Trigger

**GitHub UI** → **Workflow Dispatch** → **Input version** → **Build & Publish**

```yaml
on:
  workflow_dispatch:
    inputs:
      version:
        description: 'Release version (v0.4.0)'
        required: true
```

---

## Version Bump Decision Tree

### When to bump PATCH (v0.3.0 → v0.3.1)?

```
✅ When to PATCH:
  • Bug fix
  • Security patch
  • Critical issue
  • No feature changes
  • Backward compatible

Example:
  v0.3.0 → v0.3.1
    - Fix: SQLite connection leak
    - Fix: Turkish character encoding bug
    - Security: Update vulnerable dependency
```

### When to bump MINOR (v0.3.0 → v0.4.0)?

```
✅ When to MINOR:
  • New feature added
  • Performance improvement
  • UI enhancement
  • API addition
  • Still backward compatible

Example:
  v0.3.0 → v0.4.0
    - Feature: Auto-update notifications
    - Feature: Settings panel redesign
    - Feature: Chat export functionality
    - Improvement: 30% faster startup
```

### When to bump MAJOR (v0.3.0 → v1.0.0)?

```
✅ When to MAJOR:
  • Breaking changes
  • Major architecture change
  • Database format change
  • API redesign
  • Large feature set
  • Production ready milestone

Example:
  v0.3.0 → v1.0.0
    - Architecture: Migrate to microservices
    - Database: SQLite → PostgreSQL
    - Feature: Mobile apps launch
    - Milestone: Enterprise ready
```

---

## Legacy Tags (Deprecated)

### Old MongoDB Era Tags

```
desktop-v1.0.7  ← Confusing naming
desktop-v1.0.6  ← Not real versions
desktop-v1.0.5  ← Legacy artifact numbers
desktop-v1.0.4

Actual version in conf.json: 0.3.0
Backend: MongoDB (deprecated)
Status: ❌ NOT SUPPORTED
```

### Why Deprecated?

1. **Backend Migration**: MongoDB → SQLite
2. **API Changes**: Incompatible parameters
3. **Versioning Conflict**: Tag names don't match conf versions
4. **Support Ended**: Users should upgrade to v0.3.0

### Migration Path (from v1.0.7 to v0.3.0)

```
1. Uninstall v1.0.7
   - Settings & data are erased (old MongoDB)

2. Install v0.3.0
   - Fresh SQLite database
   - Reconfigure settings
   - Start using new features

Note: Data NOT transferred between MongoDB and SQLite versions
```

---

## Release Notes Template

### For Every Release

```markdown
## RAMADAN J.A.R.V.I.S. v0.4.0

### 🎉 Yenilikler (What's New)
- Feature 1
- Feature 2

### 🔧 Iyileştirmeler (Improvements)
- Performance: X% faster
- UX improvement

### 🐛 Hata Düzeltmeleri (Bug Fixes)
- Fixed: Issue 123
- Fixed: Issue 456

### 📥 İndirme (Download)
- Setup.exe (Windows installer)
- ZIP (Portable)

### 🔐 Doğrulama (Verification)
- SHA-256: ...
- Digital Signature: Verified

### 💾 Veri Koruma (Data Protection)
- ✅ Existing data preserved
- ✅ Settings migrated
- ✅ Rollback capability

### 🔗 Linkler (Links)
- GitHub Release
- Issue Tracker
- Discussions
```

---

## Artifact Naming Convention

### Setup Installer

```
RAMADAN.JARVIS_{VERSION}_x64-setup.exe

Examples:
  RAMADAN.JARVIS_0.3.0_x64-setup.exe
  RAMADAN.JARVIS_0.4.0_x64-setup.exe
  RAMADAN.JARVIS_1.0.0_x64-setup.exe
```

### Portable ZIP

```
RAMADAN.JARVIS_{VERSION}_x64-portable.zip

Examples:
  RAMADAN.JARVIS_0.3.0_x64-portable.zip
  RAMADAN.JARVIS_0.4.0_x64-portable.zip
```

### Checksum File

```
SHA256_CHECKSUMS.txt

Format:
{HASH}  {FILENAME}
5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5  RAMADAN.JARVIS_0.3.0_x64-setup.exe
```

---

## Continuous Integration / Continuous Delivery

### Automated Workflow

```
Commit to main
    ↓
GitHub Actions Trigger
    ↓
├─ Build Frontend (Vite)
├─ Build Python Core (PyInstaller)
├─ Build Tauri (Cargo)
├─ Create NSIS Setup.exe
└─ Generate SHA-256 Checksums
    ↓
Create DRAFT Release
    ↓
Manual Review (Optional)
    ↓
Publish Release (Manual or Auto)
    ↓
✅ Users can download
```

### Manual Workflow (For Special Releases)

```bash
# Trigger specific version
gh workflow run .github/workflows/desktop-windows.yml \
  -f version="v0.4.0"
```

---

## Upgrade Path

### From v0.3.0 to v0.4.0

```
User: Running v0.3.0
      ↓
Updater: Checks for new version
      ↓
Result: v0.4.0 available
      ↓
Dialog: "Update available" (Türkçe)
      ↓
User: Click "Şimdi Güncelle"
      ↓
System: Download Setup.exe
      ↓
System: Verify SHA-256
      ↓
System: Verify digital signature
      ↓
System: Run Setup.exe
      ↓
Installer: Upgrade (keep old data)
      ↓
System: Launch v0.4.0
      ↓
✅ Old data loaded
✅ Settings preserved
✅ Ready to use
```

### Rollback (If Update Fails)

```
If Setup.exe crashes:
  ↓
Installer: Automatic rollback
      ↓
System: Restore v0.3.0
      ↓
Dialog: "Update failed, rolled back" (Türkçe)
      ↓
User: Can try update later or report issue
```

---

## Security & Signing

### RSA Signing (Phase 2)

Each release is digitally signed:

```
Build artifact (Setup.exe)
    ↓
Sign with RSA private key (GitHub Secret)
    ↓
Create manifest with signature
    ↓
Publish to GitHub Release
    ↓
User downloads Setup.exe
    ↓
Verify signature with public key (embedded in app)
    ↓
✅ Authentic / ❌ Tampered
```

### SHA-256 Verification

```powershell
# User manually verifies (optional)
certutil -hashfile Setup.exe SHA256

# Output:
SHA256 hash of Setup.exe:
5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5
CertUtil: -hashfile command completed successfully.

# Compare with Release notes
✅ Match → Download is authentic
❌ No match → Do not install
```

---

## Maintenance & Deprecation

### Support Timeline

```
v0.3.0 (Current)
  Release: 2026-12-14
  Support: Until v0.5.0 or 6 months
  Status: ✅ Fully supported

v0.4.0 (Next)
  Release: 2026-12-21
  Support: Until v1.0.0 or 6 months
  Status: ✅ Fully supported

v0.2.0 and earlier
  Status: ⚠️ Deprecated
  Support: None
  Action: Upgrade to v0.3.0

v1.0.7 and legacy MongoDB
  Status: ❌ Unsupported
  Backend: Discontinued
  Action: Upgrade to v0.3.0
```

### Deprecation Notice

```markdown
⚠️ DEPRECATED

This version uses MongoDB backend which is no longer maintained.

Please upgrade to v0.3.0 or later for:
  • SQLite database
  • Better performance
  • Security updates
  • Latest features

Download: https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/releases/tag/v0.3.0
```

---

## Checklist for New Release

### Before Release

- [ ] Code reviewed
- [ ] Tests passed
- [ ] No breaking changes documented
- [ ] Update tauri.conf.json version
- [ ] Update Cargo.toml version
- [ ] Update CHANGELOG.md
- [ ] Prepare release notes (Türkçe & English)
- [ ] Generate/update RSA signing keys

### During Release

- [ ] Trigger GitHub Actions build
- [ ] Wait for build completion
- [ ] Download and verify artifact
- [ ] Test Setup.exe locally
- [ ] Create git tag
- [ ] Create GitHub Release
- [ ] Upload artifacts
- [ ] Add checksums
- [ ] Publish Release

### After Release

- [ ] Announce in discussions
- [ ] Update README.md
- [ ] Notify users (if applicable)
- [ ] Monitor issue reports
- [ ] Be ready for hotfix (if needed)

---

## Q&A

### Q: How often do we release?
A: When features are ready. Typically: every 2-4 weeks for minor, as needed for patches.

### Q: Can I downgrade?
A: Technically yes, but not recommended. Always backup data first.

### Q: Where do I find older versions?
A: GitHub Releases page - all versions are archived and downloadable.

### Q: Why was v1.0.x renamed to v0.3.0?
A: Version numbers were inconsistent with actual release versions. MongoDB backend was deprecated. v0.3.0 marks SQLite era start.

### Q: How do I report bugs?
A: GitHub Issues: https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/issues

---

**Next Step**: Implement RSA keys and GitHub Actions automation
