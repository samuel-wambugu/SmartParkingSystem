from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('interface', '0003_userprofile_history'),
    ]

    operations = [
        migrations.AlterField(
            model_name='userprofile',
            name='role',
            field=models.CharField(
                choices=[
                    ('ADMIN', 'Administrator'),
                    ('REVENUE_OFFICER', 'Revenue officer'),
                    ('ENFORCEMENT', 'Enforcement officer'),
                    ('ATTENDANT', 'Parking attendant'),
                    ('OPERATOR_OWNER', 'Operator owner'),
                ],
                default='ATTENDANT',
                max_length=20,
            ),
        ),
    ]
