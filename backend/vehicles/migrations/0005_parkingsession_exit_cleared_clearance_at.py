from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('vehicles', '0004_parkinglocation_parking_slot_location_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='parkingsession',
            name='exit_cleared',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='parkingsession',
            name='clearance_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
