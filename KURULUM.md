# Kurulum

1. Zip'i bilgisayarında aç.
2. GitHub'da depoya gir: **Add file → Upload files**. Açtığın klasörün **içindekileri**
   sürükle (`.github` ve `tests` klasörleri dahil) ve **Commit changes** de.
   Mac'te gizli `.github` klasörünü görmek için Finder'da `Cmd + Shift + .` bas.
3. Yüklemeden sonra `.github/workflows/fase3_vigilancia.yml` dosyasını aç. İlk satırda
   `name: Bot xG (automatico)` yazmalı. Yazmıyorsa klasör yüklenmemiştir.
4. **Settings → Actions → General → Workflow permissions → Read and write permissions**.
5. **Settings → Secrets and variables → Actions → Secrets**:
   `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID`.
6. **Actions → Bot xG (automatico) → Run workflow** ile ilk çalıştırmayı başlat.
   Logda `[seleccion] ... en la lista` satırını ara.

`data/` klasörü zip'te yok; mevcut verin korunur. İlk çalıştırmada eski maçlar
`data/historial_dias/` altına arşivlenir. Eski `estado_diario.json` olduğu gibi kullanılır.

## Ayarlar (isteğe bağlı, Actions → Variables)

| Ad | Varsayılan | Anlamı |
|----|------------|--------|
| `ZONA_HORARIA` | `Europe/Istanbul` | Özet ve rapor saati (09:00) |
| `PERMITIR_XG_ESTIMADO` | `1` | `0` yaparsan şut koordinatı olmayan maçlarda alarm gelmez |

## Dikkat

- Depo **private** ise GitHub'ın ücretsiz Actions dakikası bu botu karşılamaz.
  Public depoda standart çalıştırıcılar ücretsizdir.
- GitHub Actions sürekli çalışan bot barındırmak için tasarlanmadı; zamanlanmış
  işler gecikebilir ve GitHub kullanım şartları bu tür kullanımı kısıtlayabilir.
  Kalıcı çözüm küçük bir sunucudur: `GUARDAR_GIT` ayarlamadan `python bot.py`
  komutunu her 30 dakikada bir cron ile (`flock` kullanarak) çalıştır.
- Telegram mesajları eskisi gibi İspanyolca.
