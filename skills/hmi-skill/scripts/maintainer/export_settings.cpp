// Maintainer only: compile against the reviewed designer source and Qt Core.
// Consumers use the exported JSON; neither this executable nor Qt is required.
#include "workspace/SiteSettingsTypes.h"
#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    if (argc != 2) return 2;
    const char *kinds[] = {"Text", "Password", "Combo", "CheckBox", "Port",
                          "Integer", "Directory", "Picture", "Placeholder"};
    QJsonArray fields;
    for (const auto &d : siteSettingDefinitions()) {
        QJsonArray options;
        for (const auto &o : d.options)
            options.append(QJsonObject{{"value", o.value}, {"label", o.label}});
        fields.append(QJsonObject{{"setName", d.setName}, {"label", d.label},
            {"description", d.description}, {"defaultValue", d.defaultValue},
            {"groupId", d.groupId}, {"groupName", d.groupName},
            {"editorKind", QString::fromLatin1(kinds[int(d.editorKind)])},
            {"options", options}, {"placeholderText", d.placeholderText},
            {"minimumValue", d.minimumValue}, {"maximumValue", d.maximumValue},
            {"sectionName", d.sectionName}});
    }
    QJsonObject root{{"source", "src/workspace/SiteSettingsTypes.h"},
        {"entryPoint", "siteSettingDefinitions()"}, {"storageValueType", "string"},
        {"note", "Post-filter definitions; time-zone options reflect maintainer platform. UI min/max are not universal protocol bounds."},
        {"fields", fields}};
    QFile output(QString::fromLocal8Bit(argv[1]));
    if (!output.open(QIODevice::WriteOnly | QIODevice::Truncate)) return 3;
    auto bytes = QJsonDocument(root).toJson(QJsonDocument::Indented);
    return output.write(bytes) == bytes.size() ? 0 : 4;
}
