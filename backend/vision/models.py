from django.db import models


class VisionDetection(models.Model):
    camera_id = models.CharField(max_length=100)
    frame_id = models.CharField(max_length=100, blank=True)
    observed_at = models.DateTimeField()
    slot_id = models.CharField(max_length=12, blank=True, null=True)
    plate_number = models.CharField(max_length=12, blank=True, null=True)
    object_type = models.CharField(max_length=40, default='vehicle')
    occupied = models.BooleanField(null=True, blank=True)
    confidence = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    raw_payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-observed_at', '-created_at']
        indexes = [
            models.Index(fields=['camera_id', '-observed_at']),
            models.Index(fields=['slot_id', '-observed_at']),
        ]
