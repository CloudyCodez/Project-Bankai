# Existing-install setup fix — 0.2.5

Phone log identified extraction EACCES for .bankai-pending inside the game cache. ContentProvider calls retained the Hub caller identity during Android storage authorization. Both write and install calls now clear Binder identity after authorizing Bankai Hub and restore it in finally blocks.

Hub now asks the game to validate existing part files by exact relative path, size and ZIP CRC before fetching a part. Matching old installations receive native completion receipts and are reused. Parts with missing or different files still download. Installer input paths and expansion bounds remain restricted.

Both APKs rebuilt successfully and were installed over existing phone apps without clearing data. Hub reports version 0.2.5. Final embedded inventories cover all 15 parts, and embedded client hash matches built APK. Phone was locked during final check; UI completion and real-cache reuse remain unverified. Public release 0.2.4 has not been replaced; 0.2.5 download URL is reserved for the forthcoming release.