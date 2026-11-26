from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='VisionDetection',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('camera_id', models.CharField(max_length=100)),
                ('frame_id', models.CharField(blank=True, max_length=100)),
                ('observed_at', models.DateTimeField()),
                ('slot_id', models.CharField(blank=True, max_length=12, null=True)),
                ('plate_number', models.CharField(blank=True, max_length=12, null=True)),
                ('object_type', models.CharField(default='vehicle', max_length=40)),
                ('occupied', models.BooleanField(blank=True, null=True)),
                ('confidence', models.DecimalField(blank=True, decimal_places=4, max_digits=5, null=True)),
                ('raw_payload', models.JSONField(default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['-observed_at', '-created_at']},
        ),
        migrations.AddIndex(
            model_name='visiondetection',
            index=models.Index(fields=['camera_id', '-observed_at'], name='vision_vis_camera__7c6a3c_idx'),
        ),
        migrations.AddIndex(
            model_name='visiondetection',
            index=models.Index(fields=['slot_id', '-observed_at'], name='vision_vis_slot_id_1c7bcb_idx'),
        ),
    ]
