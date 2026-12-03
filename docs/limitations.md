# Known limitations

Written down so the report states them honestly and nobody is surprised during the pilot.

1. **Spoofing is not prevented.** LBPH recognises texture, so a clear printed photo or a phone screen held up to the
   camera can be accepted. The lecturer is in the room and reviews any surprising result.
2. **Accuracy depends on lighting and distance.** Haar detection and LBPH are classical methods; they work best with
   even, frontal light and faces at a few metres. Figures in the report hold only for the lighting, distance and
   camera written next to them (`scripts/evaluate_model.py` records these).
3. **Pose and partial faces.** Strongly turned heads, masks, or faces hidden behind another student are often not
   detected. The verification rounds tolerate some misses, and the review step catches the rest.
4. **Twins and look-alikes** can be confused. The threshold is chosen so that validation data shows no confusion,
   but this cannot be guaranteed for unseen people.
5. **Each model needs its own threshold.** Retraining changes distances, so the threshold is chosen again after
   every training run (sessions refuse to start until it is).
6. **One camera, one session at a time.** The app runs on one laptop with one camera.
7. **Email "sent" is not "read".** SMTP only confirms the mail server accepted the email. SMS has delivery reports,
   but only if the gateway provides them when asked; otherwise an SMS stays "With gateway".
8. **The Arkesel connection** follows Arkesel's published API but has only been tested against a fake gateway until
   bb sends a real test (Messages page).
9. **Times are stored in UTC.** Ghana is UTC+0, so pages show local time correctly; another time zone would need a
   change.
10. **Laptop performance.** On the i5-5200U the app processes a few frames per second, enough for rounds of one
    minute, not for real-time tracking of fast movement.
11. **Not a legal opinion.** Data protection compliance (Act 843) must be confirmed by KTU, not by this software.
